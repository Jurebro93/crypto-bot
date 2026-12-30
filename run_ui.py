"""Local web dashboard: wallets, tokens, events and the selection criteria, read-only from calendar.db, hype.db, wallets.db, rug.db, paper.db.

    python3 run_ui.py                         # http://127.0.0.1:8050 (only this computer)
    python3 run_ui.py --port 9000
    UI_PASSWORD=tajna python3 run_ui.py --host 0.0.0.0   # on a VPS: password required (user: any)

Players (Natjecanje): log in with the name from UI_USERS (default Ivan,Panda,Jure) and the password in
UI_PASS_<NAME>, e.g. UI_PASS_IVAN. The shared UI_PASSWORD still works but can only look, not trade.

Only the Python standard library. On a VPS prefer an SSH tunnel over opening the port:
    ssh -L 8050:127.0.0.1:8050 user@vps   then open http://127.0.0.1:8050 locally
"""
import argparse
import base64
import contextlib
import gzip
import hashlib
import hmac
import io
import json
import os
import re
import sys
import time
import traceback

# Own domain: SITE_URL=https://memesonar.app makes every canonical/sitemap/hreflang/og link use it (they read
# RENDER_EXTERNAL_URL), and public pages opened on the old onrender.com address move there with a 301.
SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/")
if SITE_URL:
    os.environ.setdefault("RENDER_ORIGINAL_URL", os.environ.get("RENDER_EXTERNAL_URL", ""))
    os.environ["RENDER_EXTERNAL_URL"] = SITE_URL
PUBLIC_PATH = re.compile(r"^/(hr(/.*)?|en|robots\.txt|sitemap\.xml|influencers?(/.*)?|solana-meme-coins(/.*)?|coin/.*|"
                         r"glossary(/.*)?|blog(/.*)?|best-crypto-tools(/.*)?|how-to-buy(/.*)?|rug-check(/.*)?|"
                         r"solana-market|meme-coin-season-index|solana-launchpads|solana-dex-volume|best-time-to-trade-crypto|"
                         r"telegram-channels|telegram/.*|"   # 10.11. (pregled): linked from the landing log and blogs
                         r"macro-influencers?(/.*)?|"   # 15.11. (makroinf/): 404 while the owner switch is off
                         r"pricing|check-influencer|methodology|cijene|provjeri-influencera|metodologija|"   # 28.11.
                         r"en/(pricing|cijene|check-influencer|methodology)|"   # 28.11.: old addresses, 301
                         r"bnb-chain-meme-coins|bnb-chain/coin/[^/]+|"
                         r"graduation-survival(/api-usage|/check|/sample\.tsv|/data\.json|/survival\.csv)?|macro-situation|hackathon(/what-to-do|/winners(/[a-z0-9-]+)?|/wallets|/coingecko|/analysis\.json)?|"   # 9.12. (HK-STRANICE): the cluster subpages   # 9.12. (LT2): the two public data files, noindex, nofollow   # 8.12. (HK-LISTA): the judges' sample list, noindex, nofollow   # 8.12. (ui/ltcheck): the token check   # 8.12. (ui/hackathon): noindex   # 2.12. (ui/longtailpub): noindex, not in the sitemap   # 29.11. (ui/bnbmreza): noindex, not in the sitemap
                         r"embed/.*|static/landing/.*|share/novosti\.png)$")




def slash_redirect(path):
    """23.11. (SEO): a known public path with a trailing slash ("/influencers/", "/hr/", "/coin/x/") -> the same
    path without it (301, the caller keeps the query); None for "/" and for every app path."""
    if len(path) < 2 or not path.endswith("/"):
        return None
    bare = path.rstrip("/")
    if bare and (PUBLIC_PATH.match(bare) or bare == "/dobrodosli" or re.fullmatch(r"/(en/|hr/)?autopilot", bare)):
        return bare
    return None


# 7.12. (audit): old public addresses that had no page of their own; without this they went to the app host's login
# (401). The target is the public page (same noindex policy as before: ui/makrosit decides, nothing else changes).
OLD_PUBLIC = {"/makro-situacija": "/hr/makro-situacija"}


def telegram_redirect(path, lang="hr"):
    """26.12. (vlasnik: "Telegram kanale ćemo kompletno maknuti ... samo ostaviti kao listu na javnoj stranici"): the app's
    old Telegram addresses (/telegram-kanali, /izvori and a channel's page /kol/tg:<channel>) lead to the public list in
    the reader's language; None for every other path."""
    p = path.rstrip("/").lower()
    if p in ("/telegram-kanali", "/izvori") or p.startswith("/kol/tg:"):
        return "/telegram-channels" if lang == "en" else "/hr/telegram-kanali"
    return None


def old_public_redirect(path):
    """301 target of an old public address (OLD_PUBLIC), else None.
    14.12. (val 2, spoji-trziste): also a public market page the owner merged into the Solana market page
    (ui/marketpub.moved: only the keys listed in TRZISTE_SPOJI; unset = none, so nothing changes by default)."""
    to = OLD_PUBLIC.get(path.rstrip("/") or path)
    if to:
        return to
    try:
        from ui import marketpub
        return marketpub.moved(path)
    except Exception:  # noqa: BLE001 - a broken import never blocks a page
        return None


# 22.12. (owner: the judges' page goes, its useful data moves into the app): every address of the old cluster leads to
# the tracker, the API usage page to its own page (English only, so the Croatian address opens the tracker's method).
HACKATHON_TO = {"en": "/graduation-survival", "hr": "/hr/prezivljavanje-nakon-bondanja"}
HACKATHON_API = {"en": "/graduation-survival/api-usage", "hr": HACKATHON_TO["hr"] + "#method"}
HACKATHON_GONE = "/hackathon/analysis.json"   # 410: no other file has its shape, so a redirect would feed wrong data


def hackathon_redirect(path):
    """Where an address of the removed judges' cluster leads (302 for now, an easy way back), else None.
    HACKATHON_GONE is not a redirect: do_GET answers it before this one."""
    bare = path.rstrip("/")
    lang, base = ("hr", "/hr/hackathon") if bare.startswith("/hr/") else ("en", "/hackathon")
    if bare != base and not bare.startswith(base + "/"):
        return None
    return HACKATHON_API[lang] if bare == base + "/coingecko" else HACKATHON_TO[lang]


def _with_query(to, query):
    """A redirect target with the request's query kept: before the #fragment when the target has one."""
    if not query:
        return to
    base, sep, frag = to.partition("#")
    return f"{base}?{query}{sep}{frag}"


APP_URL = os.environ.get("APP_URL", "").strip().rstrip("/") if SITE_URL else ""
if APP_URL:
    os.environ["APP_URL"] = APP_URL
# 10.11. (Jure): the public Autopilot page is SHARED, not PUBLIC: a visitor reads it on the site and a logged-in
# player reads it (and writes in its chat) on the app host, where the login cookie is; a PUBLIC path would send the
# player from the app host to the site, where nobody is logged in.
SHARED_PATH = re.compile(r"^/(static/landing/.*|hook/.*|nas-token/\d+/meta\.json|jezik|sw\.js|cekamo-deploy|healthz|"
                         r"img/t/[1-9A-HJ-NP-Za-km-z]{32,44}\.webp|"   # 15.11.: token icons (ui/tokenicons)
                         r"favicon\.ico|favicon\.svg|apple-touch-icon\.png|icon-(192|512)\.png|site\.webmanifest|"
                         r"(en/|hr/)?autopilot|autopilot/chat)$")   # served on every host


def _host(url_or_host):
    return (url_or_host or "").split("://", 1)[-1].split("/")[0].split(":")[0].lower()


def _has_lang_cookie(cookie):
    """True when the visitor chose a language (cb_lang cookie present), not only the default."""
    return any(p.strip().startswith(i18n.COOKIE + "=") for p in (cookie or "").split(";"))


def is_public(path):
    if path in ("/", "/dobrodosli", "/zatrazi-pristup") or PUBLIC_PATH.match(path):
        return True
    try:   # pages other modules add later (coin SEO, market pages) without touching this list
        from ui import public
        return bool(public._seo_page(path))
    except Exception:  # noqa: BLE001
        return False


def moved_to_site(host, path, logged_in):
    """301 target for a page opened on the wrong host, else None.
    SITE_URL alone: public pages on *.onrender.com / www.<site> move to the site; the app stays where it is.
    SITE_URL + APP_URL: the site serves only public pages (landing always at "/"), the app host only the app."""
    if not SITE_URL:
        return None
    site_host, app_host = _host(SITE_URL), _host(APP_URL)
    h = _host(host)
    if not h or h in ("localhost", "127.0.0.1"):
        return None
    shared, pub = bool(SHARED_PATH.match(path)), is_public(path)
    if h == site_host:
        if not APP_URL or shared:
            return None
        if path == "/dobrodosli":
            return SITE_URL + "/hr"
        return None if pub else APP_URL + path
    if APP_URL and h == app_host:
        if path == "/dobrodosli":
            return SITE_URL + "/hr"
        return SITE_URL + path if pub and path != "/" and not shared else None
    if not h.endswith(".onrender.com") and h != "www." + site_host:
        return None
    if APP_URL:
        if path == "/":
            return (APP_URL if logged_in else SITE_URL) + "/"
        return (SITE_URL if pub or shared else APP_URL) + path
    if path == "/" and logged_in and h != "www." + site_host:
        return None      # the dashboard itself stays where the login cookie is
    if path == "/" or PUBLIC_PATH.match(path) or h == "www." + site_host:
        return SITE_URL + path
    return None


def on_site_host(host):
    """True when the app has its own host and this request came to the public site."""
    return bool(APP_URL) and _host(host) == _host(SITE_URL)


from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ui import criteria, evidence, jobs, kol, market, overview, pages, paper, radar, tokens, usage, watch  # noqa: E402
from ui.html import PRIHODI, SHOW_ALL, esc, otvori, page  # noqa: E402
from ui import pagecache  # noqa: E402
from ui import i18n  # noqa: E402
from ui import league  # noqa: E402
from ui import deploypage  # noqa: E402
from ui import favicon  # noqa: E402
from ui import ekran  # noqa: E402
from league import store as league_store  # noqa: E402

PASSWORD = os.environ.get("UI_PASSWORD", "")
PLAYERS = {u.lower(): (u, os.environ.get(f"UI_PASS_{u.upper()}", "")) for u in league_store.env_users()}
# view-only test account for Claude's checks of the live dashboard (no player, no trading, not in Natjecanje)
VIEWER, VIEWER_PASS = os.environ.get("UI_TEST_USER", "Claude"), os.environ.get("UI_TEST_PASSWORD", "")
AUTH = bool(PASSWORD or VIEWER_PASS or any(pw for _, pw in PLAYERS.values()))
# login cookie: signed with a key derived from every password, so changing a password logs everybody out
_SECRET = hashlib.sha256(("crypto-bot-session|" + PASSWORD + "|" + VIEWER_PASS + "|" + "|".join(pw for _, pw in PLAYERS.values()))
                         .encode()).digest()
COOKIE, COOKIE_DAYS = "cb_s", 60


def PLAYERS_NAMES():
    return [p for p, _ in PLAYERS.values()]


def _sign(name, exp):
    return hmac.new(_SECRET, f"{name}|{exp}".encode(), hashlib.sha256).hexdigest()


def make_cookie(name):
    exp = int(time.time()) + COOKIE_DAYS * 86400
    return f"{base64.urlsafe_b64encode(name.encode()).decode()}.{exp}.{_sign(name, exp)}"


def cookie_user(value):
    """(ok, player or None) for a cookie value from make_cookie()."""
    try:
        b, exp, sig = value.split(".")
        name, exp = base64.urlsafe_b64decode(b.encode()).decode(), int(exp)
    except Exception:
        return False, None
    if exp < time.time() or not hmac.compare_digest(sig, _sign(name, exp)):
        return False, None
    if not name:
        return bool(PASSWORD), None
    if VIEWER_PASS and name.lower() == VIEWER.lower():
        return True, None
    from league import izbaceni, profiles
    if izbaceni.is_out(name):   # 19.11. (owner's order): a removed user's cookie no longer opens the app
        return False, None
    if not profiles.session_ok(name, exp - COOKIE_DAYS * 86400):   # "odjavi me svugdje" or a new password
        return False, None
    player, ppw = PLAYERS.get(name.lower(), (None, ""))
    if player:
        return (True, player) if ppw or profiles.has_password(player) else (False, None)
    from league import members   # registered through an invite link
    if members.reserved(name):   # 18.11. (audit): never a session as one of the tool's own accounts (real-money mirror)
        return False, None
    member = members.exists(name)
    return (True, member) if member else (False, None)


def _note_visit(who, path):
    """19.11.: a logged-in person opened a page: league/posjeti.py (files, polls, MCP and webhooks do not count).
    Never fails the request."""
    try:
        if who and AUTH:
            from league import posjeti
            if posjeti.counts(urlsplit(path or "").path):
                posjeti.note(who)
    except Exception:  # noqa: BLE001 - posjeti.note already says it once an hour
        pass


def _cookie_name(value):
    """Login name inside a cookie already checked by cookie_user (the view-only account has no player)."""
    try:
        name = base64.urlsafe_b64decode(value.split(".")[0].encode()).decode()
    except Exception:
        return None
    return VIEWER if VIEWER_PASS and name.lower() == VIEWER.lower() else None


def check_password(name, pw):
    """(ok, player or None): a player's own name + password, or the shared UI_PASSWORD with any name."""
    player, ppw = PLAYERS.get((name or "").strip().lower(), (None, ""))
    from league import izbaceni
    out = izbaceni.is_out(name) and not (VIEWER_PASS and (name or "").strip().lower() == VIEWER.lower())
    if out:   # 19.11. (owner's order, league/izbaceni.py): removed, so his own password no longer works
        player = None
    if player:
        from league import profiles
        own = profiles.check_password(player, pw)   # a password the player set in ⚙️ Postavke replaces UI_PASS_<NAME>
        if own:
            return True, player
        if own is None and ppw and hmac.compare_digest(pw.encode(), ppw.encode()):
            return True, player
    if VIEWER_PASS and (name or "").strip().lower() == VIEWER.lower():
        return hmac.compare_digest(pw.encode(), VIEWER_PASS.encode()), None
    if not player and not out:
        from league import members   # registered through an invite link
        member = members.verify(name, pw)
        if member:
            return True, member
    return bool(PASSWORD) and hmac.compare_digest(pw.encode(), PASSWORD.encode()), None


def is_admin(user):
    """Role admin (league/roles.py): UI_ADMINS, or TRADE_OWNER/Jure when UI_ADMINS is empty, plus whoever an admin
    made admin on /korisnici."""
    if not AUTH:
        return True
    from league import roles
    return bool(user) and roles.role(user) == "admin"


def role_of(who):
    """Role of the login name `who` (player, registered friend or the view-only account; None = shared password)."""
    if not AUTH:
        return "admin"   # local run without passwords
    from league import roles
    return roles.role(who)


def user_kind(user):
    """'env' (UI_USERS player), 'member' (invite link) or 'viewer' (no player: look only)."""
    if not user:
        return "viewer"
    return "env" if user.lower() in PLAYERS else "member"


def _safe_next(n):
    return n if n.startswith("/") and not n.startswith("//") and "\\" not in n else "/"


def login_page(qs, err=""):
    from ui import loginpage
    return loginpage.html(_safe_next(qs.get("next", "/")), qs.get("kao", ""), err, league_store.missing_passwords(),
                          SITE_URL)


def route(path, qs):
    from ui import umirovljeno   # 19.11.: pages of the stopped microcap strategies answer with one line
    gone = umirovljeno.page(path, qs)
    if gone:
        return gone
    if path == "/pregled":
        from ui import pocetna
        return pocetna.page(qs)
    if path == "/":
        return overview.page(qs)
    if path == "/radar":
        return radar.page(qs)
    if path == "/kol":
        return kol.page(qs)
    if path == "/kol-test":
        from ui import koltest
        return koltest.page(qs)
    if path == "/strategije":
        from ui import strategije
        return strategije.page(qs)
    if path == "/ekipe":   # 9.11.: crews and the minute check (kol/minute.py)
        from ui import ekipe
        return ekipe.page(qs)
    if path == "/kol/analize":   # 10.11. (Jure, prijedlog 3.3): the analyses that were folded under /kol, one tap away
        return kol.analize_page(qs)
    if path == "/kol-makro" or path.startswith("/kol-makro/"):   # 15.11. (makroinf/web.py): macro influencers in the app
        from makroinf import web as miweb
        h = path[len("/kol-makro/"):]
        if h == "biblioteka":   # 15.11. navečer: the library of every stored post (makroinf/appviews.py)
            return miweb.library(qs)
        return miweb.profile_page(h) if h else miweb.list_page(qs=qs)
    if path.startswith("/kol/"):
        return kol.kol_page(path[len("/kol/"):], qs)
    if path == "/wallets":
        return pages.wallets(qs)
    if path.startswith("/wallet/"):
        return pages.wallet(path[len("/wallet/"):], qs)
    if path == "/tokens":
        return tokens.page(qs)
    if path == "/tokens/jaki":   # 19.11.: the old Jaki view; do_GET redirects it to /tokens (tokens.redirect_for)
        return tokens.page({})
    if path.startswith("/token/"):
        return pages.token(path[len("/token/"):], qs)
    if path == "/provjera-ruga":   # 8.12. (USKLADI-RUG): the rug check with its measured accuracy, every role
        from ui import provjeraruga
        return provjeraruga.page(qs)
    if path == "/events":   # 19.11.: do_GET redirects it (ui/maknuto); kept for callers of route()
        return pages.events(qs)
    if path == "/watch":
        return watch.page(qs)
    if path == "/paper":
        return paper.page(qs)
    if path == "/usage":
        return usage.page(qs)
    if path == "/market":
        return market.page(qs)
    if path == "/trziste":   # 20.11. market/trziste.py: BTC, Fear & Greed, meme volume vs the tokens (14.12.: after the state card)
        from ui import trziste
        return trziste.page(qs)
    if path == "/projekti" or path.startswith("/projekti/"):   # 27.12. (vlasnik: "kreni sa stranicama za prvih 20 projekata")
        from ui import projektistr
        return projektistr.page(path, qs)
    if path == "/bnb":   # 24.11. (vlasnik: "želim to sve prikazano u frontendu"): BNB pumps, wallets, measurement (bnb/)
        from ui import bnb_stranica
        return bnb_stranica.page(qs)
    if path == "/bnb/tokeni":   # 29.11. (vlasnik: "počni prikazivati BNB kao drugu mrežu"): ui/bnbmreza.py
        from ui import bnbmreza
        return bnbmreza.app_list(qs)
    if path.startswith("/bnb/token/"):
        from ui import bnbmreza
        return bnbmreza.app_token(path[len("/bnb/token/"):], qs)
    if path == "/analitika":
        from ui import analitika
        return analitika.page(qs)
    if path == "/criteria":
        return criteria.page(qs)
    if path == "/izlazi":
        from ui import exitspage
        return exitspage.page(qs)
    if path == "/izlazi/izvori":   # 15.11. (izlazi/): the exits learned per source
        from ui import izlaziizvori
        return izlaziizvori.page(qs)
    if path == "/dugorocno":
        from ui import dugo
        return dugo.page(qs)
    if path == "/ocjena-kvalitete":   # 25.12. (kvaliteta/ocjena.py): how the score of the Tokeni list is made, every role
        from ui import ocjenastr
        return ocjenastr.page(qs)
    if path == "/korelacije":
        from ui import corrpage
        return corrpage.page(qs)
    if path == "/learn":
        from ui import learnpage
        return learnpage.page(qs)
    if path == "/novo":
        from ui import novo
        return novo.page(qs)
    if path == "/pojmovnik":
        from ui import glossarypage
        return glossarypage.page(qs)
    if path == "/racun":   # 8.12. (IZBORNIK): the fifth menu item; /vise and /mapa lead here and to /vodic (do_GET)
        from ui import racun
        return racun.page(qs)
    if path == "/vodic":
        from ui import vodic
        return vodic.page(qs)
    if path == "/vise/sustav":   # the admin's list from the old "Više" page keeps its address
        from ui import racun
        return racun.sustav_page(qs)
    if path == "/trazi":
        from ui import search
        return search.page(qs)
    if path == "/outputs":
        return pages.outputs(qs)
    if path.startswith("/outputs/"):
        return pages.output(path[len("/outputs/"):], qs)
    return None


def _owner(user):
    from trade import settings as tsettings
    return tsettings.is_owner(user)


def _no_owner(code, raw, gz):
    """25.11.: (code, html bytes) of a cached page without its own-only elements (the owner's menu items)."""
    from ui import admstrip
    body = raw if raw is not None else gzip.decompress(gz)
    return code, admstrip.strip(body.decode("utf-8"), "own-only").encode("utf-8")


def _no_free(code, raw, gz):
    """1.12.: (code, html bytes) of a cached page without its plan-free elements (the free tool / plans line on
    /pregled, kept only in the basic role's copy)."""
    from ui import admstrip
    body = raw if raw is not None else gzip.decompress(gz)
    return code, admstrip.strip(body.decode("utf-8"), "plan-free").encode("utf-8")


# 14.12. (val 2, spoji-trziste): pages with a part only friends and above may receive (class pri-only on the element).
# The part is cut out of the copy every lower role gets BEFORE the page is translated, so its text is neither in that
# reader's HTML nor sent to the translator for him. A package that needs such a part on another page adds the path.
PRI_DIJELOVI = ("/trziste",)


def _u_oba_jezika(path):
    """Pages written in both languages at once (ui/makrosit.app_frame): a reader gets his own copy (_dio)."""
    return path in PRI_DIJELOVI or path == "/projekti" or path.startswith("/projekti/")


def _dio(code, raw, gz, pri, lang):
    """(code, html bytes) of a cached page for one group of readers: without its pri-only elements (the friends' analysis on
    /trziste, 14.12.) unless pri, and (25.12.) without the finished copy in the other language (ui/makrosit.app_frame):
    half the page, and every id in it once."""
    from ui import admstrip
    body = (raw if raw is not None else gzip.decompress(gz)).decode("utf-8")
    for cls in ("ms-app-hr" if lang == "en" else "ms-app-en",) + (() if pri else ("pri-only",)):
        dio = admstrip.strip(body, cls)
        if cls != "pri-only" and "</main>" in body and "</main>" not in dio:
            # 30.12.: a half that does not close took the end of the page with it (seen in the first minutes after a start, cause not found). The page stays whole: its own style
            # shows one language. Not so for what this reader may not see, which is cut to the end
            od = body[body.rfind("<", 0, len(os.path.commonprefix((body, dio))) + 1):body.rindex("</main>")]
            print(f"ui: {cls} se ne zatvara ({len(body)} znakova, od njega do kraja {len(od)}, div {od.count('<div')}/{od.count('</div>')}): {od[:80]!r} … {od[-160:]!r}", flush=True)
            continue
        body = dio
    return code, body.encode("utf-8")


def _no_admin(code, raw, gz):
    """(code, html bytes) of a cached page without its adm-only elements."""
    from ui import admstrip
    body = raw if raw is not None else gzip.decompress(gz)
    return code, admstrip.strip(body.decode("utf-8")).encode("utf-8")


def _error_html():
    """Generic error text for the page; the traceback goes to the server log only (audit 4.11. §4.3)."""
    ref = hashlib.sha256(f"{time.time()}{os.getpid()}".encode()).hexdigest()[:8]
    print(f"ui-greska {ref}:\n{traceback.format_exc()}", file=sys.stderr, flush=True)
    try:   # 10.11. (Jure): the same error in Sentry, under the mark the page and the log show
        from ops import sentry
        sentry.capture(where=f"ui-greska {ref}")
    except Exception:  # noqa: BLE001 - the error page must still be shown
        pass
    return (f"<h1>Greška</h1><p>Stranica se nije mogla složiti. Pokušaj ponovno za minutu. "
            f"<span class=mut>Oznaka za log: {ref}</span></p>")


def _secure_flag(headers):
    """'; Secure' behind https and always on Render (audit 4.11.: not only when the proxy sends the header)."""
    return "; Secure" if headers.get("X-Forwarded-Proto") == "https" or os.environ.get("RENDER") else ""


def csrf_token(session_value):
    """Form token tied to the login cookie (double submit: cookie cb_csrf + hidden field _csrf added by page JS)."""
    return hmac.new(_SECRET, f"csrf|{session_value}".encode(), hashlib.sha256).hexdigest()[:32] if session_value else ""


# POSTs that change money, roles or settings: need a non-empty same-site Origin/Referer AND the form token
CSRF_STRICT = ("/pravi-trade/", "/korisnici/", "/postavke/", "/zahtjevi/", "/run/", "/pump-tokeni/", "/osobe/",
               "/api-kljucevi/", "/objave/")
NEW_PUBLIC = ("/pricing", "/hr/cijene", "/check-influencer", "/hr/provjeri-influencera", "/methodology",
              "/hr/metodologija")   # 28.11. (ui/naslovnica.PATHS)
NEW_ALIASES = ("/cijene", "/en/pricing", "/en/cijene", "/provjeri-influencera", "/en/check-influencer", "/metodologija",
               "/en/methodology")
CHECK_PATHS = ("/check-influencer", "/hr/provjeri-influencera")
PUMPT = "/pump-tokeni"   # 25.11.: owner-only page (ui/pumptokeni.py)


def build(path, qs, lang="hr"):
    """(code, html bytes) of a route() page with the banner, in `lang`; used through ui/pagecache (which may
    run it in a background thread, so the language is set here and not taken from the request)."""
    i18n.LANG.set(lang)
    SHOW_ALL.set(qs.get("sve") == "1")
    otvori(None)
    try:
        res = route(path, qs)
        if res is None:
            code, html = 404, page("404", "<h1>Nema te stranice</h1><p><a href=/>Na pregled</a></p>", path)
        else:
            code, html = 200, page(res[0], _banner(path) + res[1], path)
    except Exception:
        code = 500
        html = page("Greška", _error_html(), path)
    return code, i18n.translate(html).encode("utf-8")


# pages that read every hype signal (or, /ekipe and /kol, every minute candle / every call): built by build_in_child,
# never in this process. 9.11. 19:32: /ekipe (180 s) and /kol (30 s) built here took the UI process to 818 MB, the
# memory watchdog stopped it and every visitor saw Cloudflare's 502 and then the deploy page for a minute.
# 25.12. (brzina): the token lists read a few hundred rows now (0.1 s), so they are no longer among them: with no copy at
# all a visitor gets the page itself, not the "being built" one.
HEAVY = ("/pregled", "/ekipe", "/kol", "/kol/analize")
# 25.12.: the main screens with their filters. Every one has a copy in memory and on disk (served at once, also right
# after a deploy); the warmer rebuilds a view while somebody is looking at it, else once an hour if its data changed
WARM = ("/pregled", "/tokens", "/tokens?t=raspon", "/tokens?t=skok", "/wallets", "/wallets?v=aktivnost", "/trziste", "/kol")
# kept the same way, not warmed: the views of Tržište are built when somebody opens them (25.12.; time ?v=makro on the server
# before it goes to WARM: it reads the whole macro state in a process of its own)
MAIN_VIEWS = tuple(tuple(v.partition("?")[::2]) for v in WARM + (
    "/wallets?v=svi", "/market", *(f"/trziste?v={v}" for v in ("prognoza", "top30", *(("prihodi",) if PRIHODI else ()), "makro", "vijesti", "analiza"))))
# 28.12.: "/trziste" too: Sada and Makro name the same state of the market, and a copy an hour older said another one
SVJEZE = ("/trziste", "/trziste?v=makro", "/trziste?v=vijesti", "/trziste?v=top30", "/trziste?v=prognoza", *(("/trziste?v=prihodi",) if PRIHODI else ()))   # never answered older than pagecache.STALE_S
WARM_IDLE_S = int(os.environ.get("UI_WARM_IDLE_S", "3600"))
SNAPSHOT_ONLY = ("/ekipe", "/kol", "/kol/analize")   # not warmed (180 s / 30 s of CPU), their last good build is kept on disk
# 10.11.: /kol/analize holds what /kol built before (pairs, correlations, together): same child build and snapshot
BUILDING_REFRESH_S = int(os.environ.get("UI_BUILDING_REFRESH_S", "20"))
WARM_SKIP_FRESH_S = int(os.environ.get("UI_WARM_SKIP_FRESH_S", "240"))   # the warmer leaves a page younger than this alone
CHILD_NICE = int(os.environ.get("UI_CHILD_NICE", "5"))   # page builds below the request threads, above the heavy jobs
# 9.11. 22:00: the stdlib server keeps only 5 connections waiting to be accepted; with the CPU at 100 % (KOL search
# round) the 1-2 s fragment polls of a few open Autopilot tabs overflowed it, the kernel refused the rest and Render
# showed 502 (59 of them at 21:15 UTC) although the UI process was alive. A deeper backlog queues them instead.
ThreadingHTTPServer.request_queue_size = int(os.environ.get("UI_BACKLOG", "128"))


def _nice_child():
    """Page builds run at nice CHILD_NICE: below the request threads (nice 0) and above the heavy jobs (ops/heavy
    NICE). 9.11. 20:10: 1 CPU at 100 % (run_dugo + KOL round + a 45-s /pregled build) and every visitor's request,
    every 1-s Autopilot fragment, waited for CPU behind the page build."""
    try:
        os.nice(CHILD_NICE)
    except (OSError, AttributeError):
        pass


# address parameters that never change a page (ads, shares): without this each one was a page of its own, built anew
TRACKING = ("fbclid", "gclid", "ref", "_")


def canon(path, query):
    """The query string `path` is stored under: only what the page reads, so every road to one view shares one copy."""
    if not query:
        return ""
    pairs = [(k, v) for k, v in parse_qsl(query) if not k.startswith("utm_") and k not in TRACKING]
    if path in ("/pregled", "/kol"):   # these pages read no parameter but the "show every row" switch
        pairs = [p for p in pairs if p[0] == "sve"]
    elif path == "/tokens":
        pairs = [p for p in pairs if p[0] == "sve" or (p[0] == "t" and p[1] in tokens.TAB_KEYS[1:])]   # ?t=najveci is the page itself
    elif path == "/trziste":   # 25.12.: the views; an old ?d= is the analysis
        from ui import trziste
        pairs = trziste.kanon(pairs)
    elif path == "/wallets":
        pairs = pages.kanon(pairs)
    elif path == "/bnb/tokeni":
        from ui import bnbmreza
        pairs = [p for p in pairs if p[0] == "v" and p[1] in dict(bnbmreza.VIEWS) and p[1] != "mcap"][:1]
    elif path == "/market":
        pairs = [p for p in pairs if p == ("sve", "1")][:1]
    elif path == "/projekti" or path.startswith("/projekti/"):   # they read no parameter
        pairs = []
    return urlencode(pairs)


IZB_RE = re.compile(rb"<meta name=izb content=(\w+)>")


def stari_izbornik(key, gz):
    """True when a stored copy shows the menu from before a deploy. Only the light pages: /pregled and /kol cost a long child
    build, and right after a deploy they are refreshed by the first visit or at their hour, like before."""
    if key[0] in HEAVY:
        return False
    import zlib
    from ui.html import izbornik_znak
    m = IZB_RE.search(zlib.decompressobj(31).decompress(gz, 4096))      # it stands at the top of the page
    return not m or m.group(1).decode() != izbornik_znak()


def data_changed(since):
    """True when any database file was written after `since` (the warmer's reason to rebuild a view nobody looks at).
    Unreadable = True: never keep an old page because the check failed."""
    import glob
    from ui import data as ui_data
    root = os.environ.get("DATA_DIR") or ui_data.HERE
    try:
        files = [f for ext in ("*.db", "*.db-wal") for f in glob.glob(os.path.join(root, ext))]
        return not files or any(os.path.getmtime(f) > since for f in files)
    except OSError:
        return True


AGE_NOTE_S = int(os.environ.get("UI_AGE_NOTE_S", "600"))   # an older copy says from when it is


OPEN_RE = re.compile(rb"<!--pg-open-->.*?<!--/pg-open-->", re.S)   # ui/pocetna.page puts the money line between these


def with_open_real(raw, gz, line=None):
    """(raw, gz) of a stored /pregled with the line about open real-money positions as it is NOW (25.12.): a stop or a
    take-profit closes a position without any click, and a stored page can be an hour old. One small read of trade.db
    per view; when it cannot be read, the stored line stays. Copies saved before the markers existed get them here."""
    from ui import pocetna
    if line is None:
        o = pocetna.open_real()
        if o is None:
            return raw, gz
        line = pocetna.open_real_line(o) if o[0] else ""
    new = b"<!--pg-open-->" + i18n.translate(line).encode("utf-8") + b"<!--/pg-open-->"
    body = raw if raw is not None else gzip.decompress(gz)
    m = OPEN_RE.search(body)
    if m:
        if m.group(0) == new:
            return raw, gz
        return body[:m.start()] + new + body[m.end():], None
    body = re.sub(rb'<a class="pg-open".*?</a>', b"", body, flags=re.S)
    i = body.find(b"<main>")
    i = i + len(b"<main>") if i >= 0 else 0
    return body[:i] + new + body[i:], None


TOKEN_LINK_RE = re.compile(rb'(?:href="/token/|data-mint=")([1-9A-HJ-NP-Za-km-z]{32,44})')


# what ui/html.tlink prints right after the link: the copy button and the outside icons, both with the token's address
TLINK_REP_RE = re.compile(rb"\s*(?:<a [^>]*\bclass=.?cpy\b[^>]*>[^<]*</a>\s*)?(?:<span class=.?xl\b[^>]*>(?:<a .*?</a>)*</span>)?", re.S)
RED_MAX = 20000   # a row starts at most this far before its link: the search never goes back over the whole page


def _van(body, i):
    """(start, end) of what to cut for the token link at i: its list row (<li>, <tr>) when that token is the first link
    in the row, else only the link with its copy button and icons (a wallet's or an influencer's row stays)."""
    best, od = None, max(0, i - RED_MAX)
    for tag in (b"li", b"tr", b"a"):
        s = max(body.rfind(b"<" + tag + b" ", od, i), body.rfind(b"<" + tag + b">", od, i))
        end = b"</" + tag + b">"
        if s < 0 or body.find(end, s, i) >= 0:
            continue
        e = body.find(end, i)
        if e < 0:
            continue
        if tag == b"a":
            return best or (s, TLINK_REP_RE.match(body, e + len(end)).end())
        first = TOKEN_LINK_RE.search(body, s)
        href = body.find(b'href="', s, i + 6)
        if first and first.start() == i and (href < 0 or href >= i) and (best is None or s > best[0]):
            best = (s, e + len(end))
    return best


def keeps_staged(path):
    """The pages that show such a token on purpose, freshly built too: its own page and the search by exact address (with
    the warning), and the demo account, whose open positions must stay in sight."""
    return path.startswith("/token/") or path in ("/trazi", "/paper")


def without_staged(raw, gz, ts, disk=False):
    """(raw, gz) of a stored page without the tokens found staged AFTER its data was read (25.12.): a stored copy is
    answered at once, also hours old, and such a token must be on no list (kvaliteta/zdravlje). disk: the copy comes
    from an earlier process, maybe from code before the rule, so every staged token is looked for. Nothing newly found
    = the page is not even unpacked."""
    try:
        from kvaliteta import zdravlje
        # two minutes back: the build may have read the rule from its own one-minute memory
        lose = {m for m, od in zdravlje.nezdrav_od(timeout=zdravlje.ULAZ_S).items() if disk or od > ts - 120}
        if not lose:
            return raw, gz
        body = raw if raw is not None else gzip.decompress(gz)
        out, end = [], 0
        for m in TOKEN_LINK_RE.finditer(body):
            if m.start() < end or m.group(1).decode() not in lose:
                continue
            cut = _van(body, m.start())
            if cut and cut[0] >= end:
                out.append(body[end:cut[0]])
                end = cut[1]
        return (b"".join(out) + body[end:], None) if end else (raw, gz)
    except Exception as e:  # noqa: BLE001 - the page is answered as it was stored
        print(f"zdravlje: spremljena stranica: {type(e).__name__}: {e}"[:200], flush=True)
        return raw, gz


def age_note(ts, before, lang="hr", href="", now=None, failed=False):
    """The line that says from when the data of a stored page is, "" while that is less than AGE_NOTE_S ago and after the last change made in the app (25.12.). failed: the
    last build of it did not succeed, so no new one is promised."""
    now = now or time.time()
    age = max(0, now - ts)
    if age < AGE_NOTE_S and not before:
        return ""
    from ui import redak
    en = lang == "en"
    t = redak.zg(ts)
    at = time.strftime("%H:%M", t) if age < 20 * 3600 else f"{t.tm_mday}.{t.tm_mon}. " + time.strftime("%H:%M", t)
    m = int(age // 60)
    ago = f"{m} min" if m < 120 else f"{m // 60} h"
    if before:
        txt = (f"This copy is from {at}, before the last change in the app." if en else
               f"Ova je kopija od {at}, prije zadnje promjene u aplikaciji.")
    else:
        txt = f"Data from {at} ({ago} ago)." if en else f"Podaci od {at} (prije {ago})."
    a = f'<a href="{esc(href)}" onclick="location.reload();return false">'      # keeps the place on the page (its #)
    tail = (f'A newer page is being prepared: {a}reload</a> in a moment.' if en else
            f'Novija se stranica priprema: {a}učitaj ponovno</a> za koji trenutak.')
    if failed:
        tail = ("The last attempt to prepare a newer page failed; the app keeps trying." if en else
                "Zadnji pokušaj da se složi novija stranica nije uspio; aplikacija pokušava ponovno.")
    return f'<p id=pc-age translate=no style="margin:0 0 12px;font-size:14px;color:var(--mut)">{txt} {tail}</p>'


def with_age(raw, gz, ts, before, lang="hr", href="", now=None, failed=False):
    """(raw, gz) of a stored page with that line on top (age_note); a page inside the limit is returned untouched."""
    note = age_note(ts, before, lang, href, now, failed).encode()
    if not note:
        return raw, gz
    body = raw if raw is not None else gzip.decompress(gz)
    i = body.find(b"<main>")
    if i < 0:   # no place for it: still never silently old
        return note + body, None
    i += len(b"<main>")
    return body[:i] + note + body[i:], None


# POSTs that cannot change what a main screen shows (settings, invitations, our token, API keys, starting a job): they
# leave the main copies as they are. Every other POST marks them as older than the change (ui/pagecache.changed)
POST_BEZ_GLAVNIH = ("/postavke/", "/korisnici/", "/zahtjevi/", "/natjecanje/", "/nas-token/", "/api-kljucevi/", "/run/",
                    "/objave/")


def warm_build(path):
    """build_in_child for the warmer: when the page was built less than WARM_SKIP_FRESH_S ago (a visitor's refresh or
    the previous pass) the cached copy is kept, instead of another 22-45 s child build next to the heavy jobs every
    UI_WARM_EVERY_S whether anyone looked or not (9.11. 20:10, 1 CPU at 100 %). 9.11. (audit): pagecache.warm now
    skips such a page before calling this (skip_fresh_s), so the stored copy is not re-packed with a new time; this
    check stays as the guard for a visitor's build that landed in between."""
    with pagecache._lock:
        hit = pagecache._store.get((*path.partition("?")[::2], None))
    if hit and time.time() - hit[0] < WARM_SKIP_FRESH_S:
        return 200, gzip.decompress(hit[3])
    return build_in_child(path)


def _building_html(path):
    """The 503 "being built" page: refreshes itself (meta refresh + Retry-After in _send) and offers the pages that
    never wait (Autopilot, Natjecanje), so it is a short wait, not a dead end (9.11. 18:08-18:17: Pregled was this
    page for 10 min and the only way on was to keep clicking)."""
    body = (f"<h1>Stranica se trenutno slaže</h1><p>Poslužitelj je zauzet drugim poslom; stranica se gradi u pozadini "
            f"i ova se sama osvježava za {BUILDING_REFRESH_S} s. Pokušaj ponovno za minutu ako se ne pojavi.</p>"
            f"<p><a href=/wallets>Novčanici</a> · <a href=/tokens>Tokeni</a> · <a href=/>Na pregled</a></p>")
    html = page("Stranica nije dostupna", body, path)
    meta = f'<meta http-equiv="refresh" content="{BUILDING_REFRESH_S}">'
    html = html.replace("<head>", "<head>" + meta, 1) if "<head>" in html else meta + html
    return 503, i18n.translate(html).encode("utf-8")


def _last_copy(path, why):
    """(code, html bytes) when the child could not render `path`: the last snapshot pagecache saved on disk (served as
    a 200 so the visitor sees data; its age shows in the page), or the self-refreshing 503 (_building_html). 9.11.
    (audit P33): never build(path) here instead; the HEAVY pages hold ~200 MB of rows and this process also runs the
    copy/auto-sell loop and the webhooks, so an OOM or a watchdog SIGTERM here stops real-money copies for 30 s+."""
    p, _, q = path.partition("?")
    snap = pagecache._load_snap((p, q, None), stale_ok=True)
    if snap:
        print(f"ui: {why}, služim zadnju spremljenu kopiju {path}", flush=True)
        return pagecache.Old((200, gzip.decompress(snap[3])))   # 25.12.: it keeps its own time, never "built now"
    print(f"ui: {why}, nema spremljene kopije {path}", flush=True)
    return _building_html(p)


def _light_slot():
    """25.12.: the child of a light page (not in HEAVY) reads little, so it does not take the lock of the heavy jobs."""
    import contextlib
    return contextlib.nullcontext(None)


def build_in_child(path):
    """(code, html bytes) of `path` ("/tokens" or "/tokens?t=novi") rendered by a short child process
    (`run_ui.py --render PATH`).

    The overview and the token list read every hype signal; built inside this long-lived server that memory stayed
    with it (~200 MB) and the 512 MB server ran out of memory every few minutes (1.11.). A child gives it all back
    when it ends. 9.11. (audit P33): when the heavy lock stays busy for 60 s, or the child fails or times out, the
    last saved copy (or a 503) is served instead of building here (_last_copy); this process never builds HEAVY pages."""
    import subprocess
    from ops import health, heavy
    try:
        # 9.11. 19:05: used to wait up to 60 s for the lock; with run_dugo (29 min) and wallets score holding it one
        # after another, every visit to Pregled after a click waited the full minute and the browser showed the deploy
        # page. Now: lock free -> build under it; busy but RAM for a child (UI_BUILD_FREE_MB) -> build next to the
        # heavy job (the lock guards memory, 2.11. was a 512 MB server); busy and tight -> last copy at once.
        light = path.partition("?")[0] not in HEAVY
        with (_light_slot() if light else heavy.slot(wait=0, label="gradnja stranice")) as got:
            if light:
                free = health.container_free_mb()
                if free is not None and free < float(os.environ.get("UI_LIGHT_FREE_MB", "250")):
                    return _last_copy(path, f"slobodno {free:.0f} MB, dijete za {path} ne krećem")
            elif not got:
                free = health.container_free_mb()
                who = heavy.holder() or "nepoznat posao"
                if heavy.holder("b"):   # 8.12. (noc): a lane-b job can hold memory while lane a is busy too
                    who += f"; traka b: {heavy.holder('b')}"
                if free is not None and free < float(os.environ.get("UI_BUILD_FREE_MB", "600")):
                    return _last_copy(path, f"brava zauzeta ({who}), slobodno {free:.0f} MB, "
                                            f"dijete za {path} ne krećem")
                print(f"ui: brava zauzeta ({who}), slobodno "
                      f"{free if free is None else round(free)} MB: gradim {path} bez brave", flush=True)
            r = subprocess.run([sys.executable, os.path.abspath(__file__), "--render", path], capture_output=True,
                               timeout=int(os.environ.get("UI_CHILD_TIMEOUT_S", "300")), preexec_fn=_nice_child)
        for ln in r.stderr.decode(errors="replace").splitlines():
            if ln.startswith("ui-tijek:"):   # where a slow build spent its time
                print(ln, flush=True)
        if r.returncode == 0 and r.stdout:
            return 200, r.stdout
        why = f"dijete za {path} nije uspjelo ({r.returncode}): {r.stderr.decode(errors='replace')[-300:]}"
    except subprocess.TimeoutExpired:
        why = f"dijete za {path} predugo"
    return _last_copy(path, why)


def english(raw, gz, lang):
    """(200, html bytes, keep) in `lang` from a Croatian page as pagecache keeps it. 13.11. (Jure: the token page was
    Croatian in English): new text is translated while the visitor waits (up to i18n.SYNC_S), and a copy that is still
    partly Croatian is not cached (keep=False), so the next view is built again with the translations that arrived."""
    html = (raw if raw is not None else gzip.decompress(gz)).decode("utf-8")
    i18n.LANG.set(lang)
    out = i18n.translate(html, wait=i18n.SYNC_S)
    return 200, out.encode("utf-8"), i18n.last_missing() == 0


def english_json_html(body):
    """A JSON answer whose "html" holds page parts (Autopilot's /api/first): those parts in English (ui/i18n), the
    numbers as they are. Unreadable JSON is returned unchanged."""
    try:
        d = json.loads(body)
    except ValueError:
        return body
    parts = d.get("html") if isinstance(d, dict) else None
    if not isinstance(parts, dict):
        return body
    d["html"] = {k: i18n.translate(v) if isinstance(v, str) else v for k, v in parts.items()}
    return json.dumps(d, ensure_ascii=False)


def english_search_json(body):
    """/api/trazi in English: page names, descriptions and sections and the tokens' "seen in" words through ui/i18n
    (dictionary only; the kinds of projects; names of tokens, KOLs and wallets stay as they are)."""
    try:
        d = json.loads(body)
    except ValueError:
        return body
    for p in d.get("pages") or []:
        for k in ("name", "desc", "sec"):
            if isinstance(p.get(k), str):
                p[k] = i18n.t(p[k])
    for p in d.get("projekti") or []:
        p["ime"], p["vrsta"] = i18n.t(p["ime"]), i18n.t(p["vrsta"])
    for t in d.get("tokens") or []:
        t["src"] = [i18n.t(x) if isinstance(x, str) else x for x in t.get("src") or []]
    return json.dumps(d, ensure_ascii=False)


def _banner(path):
    """Nothing on top of pages any more (2.11.): spend warnings are on /usage (Sustav → Potrošnja)."""
    return ""


INDEXNOW_KEY = os.environ.get("INDEXNOW_KEY") or "53304b4b6b6e41d29b627ea3eee88c18"


class Handler(BaseHTTPRequestHandler):
    user = os.environ.get("UI_LOCAL_USER") if not AUTH else None   # local run without passwords: play as this name
    who = user
    role = "admin" if not AUTH else "osnovni"   # league/roles.py; set again by _authorized on every request
    _promjena = None   # 25.12.: path of the POST being answered, when it may change what pages show
    asistent = False   # 22.12. (ui/asistent.py): True only while a request with the assistant's valid key is answered
    _kad = None        # 28.12. (ui/ekran.py): when the data of the page being answered is from, for the top bar of the new look

    @property
    def novi(self):
        """28.12.: does this reader get the new look (ui/ekran.py). The assistant, who has no cookie, sees what everybody sees; a preview where he asks for it (?novi=1)."""
        if self.asistent:
            return ekran.nacin() == "svi" or ekran.nacin() == "pregled" and "novi=1" in urlsplit(self.path).query.split("&")
        return ekran.vidi(self.role, self.headers.get("Cookie"))

    def _asistent_gate(self):
        """22.12.: True when the request carried the assistant's header and is answered here; a page it may read goes on
        to _do_get (self.asistent set, nobody logged in, admin's view). Runs before any routing, so nothing that is not
        on ui/asistent's lists is ever reached with the key."""
        self.asistent = False
        from ui import asistent as asi
        if not asi.otisak():   # not configured: the feature does not exist
            return False
        head = asi.zaglavlje(self.headers)
        raw = urlsplit(self.path).path
        path = unquote(raw)
        if not asi.applies(head, path, _host(self.headers.get("Host")), _host(APP_URL), _host(SITE_URL)):
            return False
        self._public, self._index, self._robots, self.lang = False, False, None, "hr"
        self.asistent = True   # from here on: no cookie leaves, no-store, noindex (send_header, end_headers)
        self.user, self.who, self.role = None, None, "osnovni"
        got = asi.check(head, self._client_ip())
        if got != "ok":
            return self._asistent_kraj(429 if got == "previse" else 401, "previše pokušaja" if got == "previse" else "krivi ključ")
        self.who, self.role = asi.IME, "admin"
        post = self.command == "POST"
        rid = asi.zapisi(self.command, path, promjena=post and asi.post_ok(raw))
        self._asistent_status, promjena = None, False
        try:
            if self.command not in ("GET", "HEAD", "POST") or not (asi.post_ok(raw) if post else asi.get_ok(path)):
                return self._asistent_kraj(403, "asistent ovo ne smije")
            if not post:
                self._do_get()
            elif rid is None:   # a change that cannot be written down does not happen
                return self._asistent_kraj(503, "zapis nije moguć, ništa nije promijenjeno")
            else:
                from ui import landing
                self._read_body(10_000)
                promjena = True   # also when it breaks half way: the record then stays among the changes
                loc = landing.admin_post(raw, asi.IME, {}, admin=True)
                promjena = "?ok=" in loc   # without it nothing was changed (unknown or already handled request)
                self._redirect(loc)
            return True
        finally:
            asi.status(rid, self._asistent_status, promjena)

    def _asistent_kraj(self, code, text):
        if self.command == "POST":   # taken off the wire only so that the answer is not lost when the connection closes
            try:
                self.rfile.read(max(0, min(int(self.headers.get("Content-Length") or 0), 100_000)))
            except (ValueError, OSError):
                pass
        body = json.dumps({"error": text}, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return True

    def _zaboravi(self, code):
        """25.12.: the page copies a POST changed are forgotten when its answer starts: after the change is saved and
        before the browser can ask for the next page (they were emptied before the change, so a page built meanwhile
        kept the old state). A refused POST (403) changed nothing."""
        path, self._promjena = self._promjena, None
        if path and code != 403:
            pagecache.changed(main=not path.startswith(POST_BEZ_GLAVNIH))

    def send_response(self, code, message=None):
        self._asistent_status = code
        if self._promjena:
            self._zaboravi(code)
        super().send_response(code, message)

    def send_header(self, keyword, value):
        """An answer to the assistant's key never sets a cookie; its cache and robots headers are end_headers' own."""
        if self.asistent and keyword.lower() in ("set-cookie", "cache-control", "x-robots-tag"):
            return
        super().send_header(keyword, value)

    def end_headers(self):
        if self.asistent:
            super().send_header("Cache-Control", "no-store")
            super().send_header("X-Robots-Tag", "noindex, nofollow")
        super().end_headers()

    def _vlasnik(self, path):
        """The name the owner's own page is built for: the owner's, for himself and for the assistant on the read-only
        pages of ui/asistent.OWNER_OK; None for everybody else."""
        from trade import settings as tsettings
        if tsettings.is_owner(self.user):
            return self.user
        if self.asistent:
            from ui import asistent as asi
            return tsettings.owner() if path in asi.OWNER_OK else None
        return None

    def _set_lang(self):
        """cb_lang cookie -> self.lang and the i18n context of this request."""
        self.lang = "hr"
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == i18n.COOKIE and v in ("hr", "en"):
                self.lang = v
        if self.asistent:   # 23.12.: no cookie next to the key; this header reads the app as an English user does
            self.lang = "en" if self.headers.get("X-Memesonar-Jezik") == "en" else "hr"
        i18n.LANG.set(self.lang)

    def do_GET(self):
        # 20.11. (2): a request whose handling raises this process by 150+ MB is named in the log (ops/mem.watch)
        from ops import mem
        with mem.watch(urlsplit(self.path).path):
            if self._asistent_gate():
                return None
            return self._do_get()

    def do_HEAD(self):
        """3.12. (SEO): HEAD was 501 (BaseHTTPRequestHandler has no do_HEAD); crawlers and link checkers use it. The
        GET answer with the same status and headers, the body dropped."""
        real = self.wfile

        class _Sink:
            def write(self, b):
                return len(b)

            def flush(self):
                pass

        def flush_headers():
            if getattr(self, "_headers_buffer", None):
                real.write(b"".join(self._headers_buffer))
                self._headers_buffer = []
        self.flush_headers = flush_headers
        self.wfile = _Sink()
        try:
            return self.do_GET()
        finally:
            self.wfile = real
            try:
                real.flush()
            except OSError:
                pass

    def do_POST(self):
        from ops import mem
        with mem.watch("POST " + urlsplit(self.path).path):
            if self._asistent_gate():
                return None
            try:
                return self._do_post()
            finally:
                if self._promjena:   # 25.12.: it raised before any answer, maybe after the change was saved
                    self._zaboravi(500)

    def _do_get(self):
        self._index = False   # every page is noindex unless it is one of the public, indexable ones
        self._robots = None   # the X-Robots-Tag of a noindex page (default "noindex, nofollow")
        self._public = False  # public pages have their own English version and are never run through ui/i18n
        self._set_lang()
        ok = not AUTH or self._authorized()
        u = urlsplit(self.path)
        path, qs = unquote(u.path), dict(parse_qsl(u.query))
        if path in favicon.PATHS:   # icons on every host, no login
            body, ctype = favicon.get(path)
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=604800")
            self.end_headers()
            return self.wfile.write(body)
        if path == f"/{INDEXNOW_KEY}.txt":   # 3.12. (SEO): IndexNow key file (Bing, Yandex...); public by design
            return self._send(200, INDEXNOW_KEY.encode("ascii"), "text/plain", cache_control="public, max-age=86400")
        if path.startswith("/img/t/"):   # 15.11.: token icons through our own address (ui/tokenicons), every host, no login
            return self._token_icon(path)
        if path.startswith("/admin/export/"):   # 7.11.: read-only database copy for offline analysis (EXPORT_KEY)
            return self._export(path[len("/admin/export/"):], qs)
        if path.startswith("/api/mcp/"):   # 10.11.: the MemeSonar MCP server's data (Bearer MCP_API_KEY), no login
            return self._mcp_get(path, qs)
        if path.startswith("/api/v1/"):   # 27.11.: the public API, a key per user (ui/javniapi.py), no login, every host
            return self._api_v1(path, qs)
        if path in ("/data-package", "/hr/skup-podataka", "/data-package/sample.csv", "/data-package/",
                    "/hr/skup-podataka/"):
            # 21.12. (paket, ui/paketstr.py): the public description of the graduation data set and its free sample.
            # Only while the owner's switch is on; off = this block does nothing and each path answers as before.
            # noindex, outside the sitemap; the app host and the old hosts send a visitor to the site like any
            # public page; no build yet = the site's 404
            from ui import paketstr
            if paketstr.javno_on() and path.endswith("/"):   # one address per page: the one without the slash
                return self._redirect(path.rstrip("/") + (f"?{u.query}" if u.query else ""), code=301)
            if paketstr.javno_on():
                h = _host(self.headers.get("Host"))
                if SITE_URL and h and h != _host(SITE_URL) and ((APP_URL and h == _host(APP_URL))
                                                                or h.endswith(".onrender.com")
                                                                or h == "www." + _host(SITE_URL)):
                    return self._redirect(SITE_URL + path + (f"?{u.query}" if u.query else ""), code=301)
                self._public, self._index = True, False
                code, body, ctype, self._robots, wait = paketstr.public_answer(path, self._client_ip())
                if wait:   # the sample's limit: 429 with Retry-After, like the tracker's data route
                    self.send_response(code)
                    self.send_header("Content-Type", f"{ctype}; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Retry-After", str(int(wait)))
                    self.send_header("X-Robots-Tag", self._robots)
                    self.end_headers()
                    try:
                        self.wfile.write(body)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    return None
                return self._send(code, body, ctype)
        if path == "/mcp":   # 10.11.: the hosted MCP endpoint answers POST only (no server-initiated stream)
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        if path.rstrip("/") == HACKATHON_GONE:   # 22.12.: the judges' cluster is gone, on every host
            self._robots = "noindex, nofollow"
            return self._send(410, b'{"error":"gone"}', "application/json")
        to = hackathon_redirect(path)
        if to:
            return self._redirect(_with_query(to, u.query), code=302)
        to = old_public_redirect(path) or slash_redirect(path)   # 23.11. (SEO): "/influencers/" was the 401 login page
        if to:
            return self._redirect(_with_query(to, u.query), code=301)
        if path == "/robots.txt" and APP_URL and _host(self.headers.get("Host")) == _host(APP_URL):
            # 23.11. (SEO): the app host has its own robots.txt (nothing there is for search), no 301 to the site
            from ui import public
            self._index = True
            return self._send(200, public.APP_ROBOTS.encode("utf-8"), "text/plain", cache_control="public, max-age=3600")
        to = moved_to_site(self.headers.get("Host"), path, ok and AUTH)
        if to:
            return self._redirect(to + (f"?{u.query}" if u.query else ""), code=301)
        if path.startswith("/static/font/"):   # 28.12. (ui/ekran.py): the font of the new look, the same for everybody
            return self._static(path[len("/static/font/"):], ekran.FONT, r"[A-Za-z]+-[A-Za-z]+\.woff2", "public, max-age=31536000, immutable")
        if path == "/jezik":
            return self._lang_switch(qs)
        from ui import maknuto   # 19.11. (vlasnik): Eventi, Zadnji sken, Za WhatsApp, Ideje, Natjecanje are gone
        to = maknuto.redirect(path)
        if to:
            return self._redirect(to, code=303)
        to = telegram_redirect(path, self.lang)
        if to:   # 302: the target depends on the reader's language
            return self._redirect(to, code=302)
        gone = autopilot_gone(path)
        if gone:   # 27.11. (vlasnik: "Autopilot ... uklanja se potpuno", ops/autopilot_off): 410 + a simple page
            return self._gone(*gone)
        if path in ("/sw.js", deploypage.PATH, "/healthz"):   # deploy page + its service worker, every host, no login
            if path == "/sw.js":
                return self._send(200, deploypage.sw_js().encode("utf-8"), "text/javascript")
            if path == "/healthz":
                return self._send(200, b"ok", "text/plain")
            self._public = True   # 15.11.: English unless clearly Croatian (/hr address or cb_lang=hr cookie)
            return self._send(200, deploypage.html(deploypage.lang_for(path, self.headers.get("Cookie") or "")).encode("utf-8"))
        if path == "/prijava":
            return self._login(qs)
        if path == "/registracija":
            from ui import register
            return self._send(200, register.page_html(qs, novi=self.novi).encode("utf-8"))
        if path in NEW_PUBLIC or path in NEW_ALIASES:   # 28.11.: prices, the free check, the methodology
            return self._new_public(path, qs)
        if path == "/graduation-survival/sample.tsv":   # 8.12. (HK-LISTA): the judges' sample list, plain text
            return self._longtail_sample()
        if path in ("/graduation-survival/data.json", "/graduation-survival/survival.csv"):   # 9.12. (LT2): public data
            return self._longtail_data(path)
        site = on_site_host(self.headers.get("Host"))
        if path in ("/dobrodosli", "/hr", "/en") or (path == "/" and (site or not ok and not APP_URL)):
            # public sales page (English main); with an own app host, "/" on the site is always this page
            self._public = True
            from ui import landing
            if path == "/en" and (site or not ok):
                return self._redirect("/", code=301 if site else 303)
            lang = "en" if path in ("/", "/en") else "hr"   # /en: the English page for logged-in users (canonical /)
            from ui import seoindex   # 23.11.: the policy of ui/seoindex (the homepage is always in its core)
            self._index = path not in ("/dobrodosli", "/en") and seoindex.indexable(path)
            return self._send(200, landing.page_html(qs, logged_in=ok and AUTH and not site, ok=qs.get("poslano") == "1", lang=lang)
                              .encode("utf-8"))
        from ui import ltcheck
        if ltcheck.is_path(path):   # 8.12. (Long Tail plus): check one token; noindex, nofollow, no-store, own limits
            self._public, self._index, self._robots = True, False, "noindex, nofollow"
            # A HEAD request never starts a live check (do_HEAD runs do_GET and drops the body): it gets the empty form.
            code, body = ltcheck.handle("GET", path, {} if self.command == "HEAD" else qs, None, self._client_ip(),
                                        self.headers.get("User-Agent") or "", "hr" if path.startswith("/hr/") else "en")
            return self._send(code, body)
        from ui import public
        # 23.11. (hitno): a visitor who is not logged in builds an uncached public page only with a free slot
        # (ui/javniteret: crawler bursts of per-entity pages stopped this process 11 times in 2.5 days)
        pub = public.route(path, gate=not (AUTH and ok))
        if pub:   # public pages: indexable only when ui/seoindex says so (its core); robots.txt, sitemap.xml
            from ui import seoindex
            self._public = True
            self._index = pub[0] == 200 and seoindex.indexable(path)
            if pub[0] == 200 and not self._index:   # 23.11. (SEO): reachable, its links followed, not in the index
                self._robots = "noindex, follow"
            from ui import bnbmreza
            if bnbmreza.is_public(path):   # 29.11. (vlasnik, crawl budget): BNB pages never indexed, links not followed
                self._index, self._robots = False, "noindex, nofollow"
            from ui import longtailpub
            if longtailpub.is_public(path):   # 2.12. (owner, crawl budget): Long Tail pages never indexed
                self._index, self._robots = False, "noindex, follow"
            from ui import makrosit
            if makrosit.is_public(path):   # 4.12.: noindex until the owner sets MAKRO_INDEX=1, then indexable
                self._index, self._robots = ((pub[0] == 200, None) if makrosit.index_on() else (False, "noindex, follow"))
            if pub[0] == 410:   # 23.11. (SEO): a Telegram channel that is not on the filtered list: gone, cacheable
                self._robots = "noindex"
                return self._send(410, pub[1], pub[2], cache_control="public, max-age=86400")
            if pub[0] == 503:   # the gate: Retry-After, no noindex header, no login page (23.11.)
                from ui import javniteret
                return self._send(503, pub[1], pub[2], retry_after=javniteret.RETRY_AFTER)
            if path in ("/robots.txt", "/sitemap.xml") and pub[0] == 200:
                # 23.11. (SEO): Cloudflare keeps them an hour, so a restart of this process never hides robots.txt
                return self._send(pub[0], pub[1], pub[2], cache_control="public, max-age=3600")
            return self._send(pub[0], pub[1], pub[2])
        if path.startswith("/static/landing/"):
            return self._static(path[len("/static/landing/"):])
        if path == "/share/novosti.png":   # 5.11.: the day's "what is new" card for the evening X post (public)
            from ui import sharecard
            day = (qs.get("d") or "").strip() if isinstance(qs, dict) else ""
            lang = "hr" if isinstance(qs, dict) and qs.get("lang") == "hr" else "en"
            body = sharecard.png(day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None, lang=lang)
            if not body:
                return self._send(404, b"")
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=600")
            self.end_headers()
            return self.wfile.write(body)
        if path in ("/autopilot", "/en/autopilot", "/hr/autopilot", "/autopilot/chat", "/autopilot/zivo"):   # 10.11. (Jure): public Autopilot page, its chat and its live parts
            return self._autopilot(path, qs, ok)
        m = re.fullmatch(r"/nas-token/(\d+)/meta\.json", path)
        if m:   # public token metadata: wallets, pump.fun and explorers read it without logging in
            from ui import nastoken
            body = nastoken.meta_json(int(m.group(1)))
            return self._send(200 if body else 404, (body or "{}").encode("utf-8"), "application/json")
        if path == "/odjava":
            return self._redirect("/prijava", cookie=f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax")
        if path.startswith("/avatar/") and ok:
            return self._avatar(path[len("/avatar/"):])
        if not ok:
            # a login form instead of the browser's own password box: phones and in-app browsers often never show
            # that box, the page then just stays blank. 401 without WWW-Authenticate, so no box pops up.
            nxt = path + (f"?{u.query}" if u.query else "")
            return self._send(401, login_page({"next": nxt}).encode("utf-8"))
        # 8.12. (IZBORNIK): the two pages the five-item menu replaced and the retired strategy pages lead to the living
        # page (303, the exact address, GET only; /paper/izlaz and /api/paper are other addresses). The old view of a
        # retired page (weights, thresholds, rules of strategies we no longer run; audit 8.12., proposal 4) stays the
        # admin's: only an admin's ?arhiva=1 passes, for everyone else the parameter changes nothing
        from ui import umirovljeno
        to = maknuto.MENU.get(path) or umirovljeno.redirect(path, qs, admin=not AUTH or self.role == "admin")
        if to:
            return self._redirect(to, code=303)
        # 14.12. (val 2, spoji-influenceri): the influencer screens folded into the two views of /kol (ui/kol.spojeno)
        to = kol.spojeno(path, qs, admin=not AUTH or self.role == "admin")
        if to:
            return self._redirect(to, code=303)
        from league import roles
        need = roles.deny_get(path, self.role)
        if need:   # checked on the server for every page, not only hidden in the menu
            return self._forbidden(path, need)
        if path == "/pregled" and "novi" in qs and not self.asistent:   # 28.12.: the preview of the new look, on and off
            ck = ekran.kolacic(self.role, qs["novi"])
            if ck:
                return self._redirect(path, cookie=ck + _secure_flag(self.headers))
        if path == "/korisnici":
            from ui import userroles
            try:
                html = page(*userroles.page(qs, self.who, PLAYERS_NAMES(), VIEWER if VIEWER_PASS else None), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/postavke":
            from ui import settings
            try:
                html = page(*settings.page(qs, self.user, user_kind(self.user), self.lang), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/zahtjevi":
            from ui import landing
            try:
                html = page(*landing.admin_page(qs, self.user, admin=self.asistent, nov=self.novi), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/kol-insajderi":
            # 16.11. (vlasnik, insajderi/kolwallets.py): the influencers' probably linked wallets. The OWNER only,
            # checked here on the server (inferences about named people: no other account, no cached copy, never a
            # public page); the page is built per request from insajderi.db (a few small reads).
            from trade import settings as tsettings
            from ui import kolinsajderi
            if not tsettings.is_owner(self.user):
                body = ("<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ovu stranicu vidi samo vlasnik.</p>"
                        "<p><a href=/kol>← Na influencere</a></p></div>")
                return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"))
            try:
                html = page(*kolinsajderi.page(qs, self.user), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/tocnost":
            # 27.11. (vlasnik: "Every score shown on the site gets its own measured accuracy"; ui/tocnost.py): the whole
            # table, the OWNER only, checked here on the server before anything is read; never cached, never public
            from ui import tocnost as _toc
            if not self._vlasnik(path):
                body = ("<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ovu stranicu vidi samo vlasnik.</p>"
                        "<p><a href=/>← Na početnu</a></p></div>")
                return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"))
            try:
                html = page(*_toc.page(qs, self._vlasnik(path)), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/osobe" or path.startswith("/osobe/"):
            # 27.11. (vlasnik, osobe/): wallets grouped into persons. Behind the login (noindex like every page here);
            # the possible links to X accounts only for the OWNER, decided here on the server (defamation risk,
            # osobe/xveza.py). Built per request from osobe.db (a few small reads).
            from trade import settings as tsettings
            from ui import osobe as uosobe
            try:
                if path == "/osobe":
                    html = page(*uosobe.page(qs, self.user), path)
                else:
                    html = page(*uosobe.profile_page(path[len("/osobe/"):], qs, self.user,
                                                     owner=tsettings.is_owner(self.user)), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/novcanici-admin":
            # 19.11. (vlasnik: "the admin must have a dashboard with more data about the wallets than an ordinary
            # user"; ui/novadmin.py): the OWNER only, checked here on the server like /kol-insajderi and /stanje, before
            # anything is read; the rendered page is kept by pagecache under its own key (read-only reads, no network)
            from ui import novadmin
            vlasnik = self._vlasnik(path)
            if not vlasnik:
                body = ("<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ovu stranicu vidi samo vlasnik.</p>"
                        "<p><a href=/wallets>← Na novčanike</a></p></div>")
                return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"))

            def build_admin(q=qs, lang=self.lang):
                try:
                    html = page(*novadmin.page(q, vlasnik), path)
                except Exception:
                    return 500, page("Greška", _error_html(), path).encode("utf-8")
                if lang == "en":
                    html = i18n.translate(html)
                return 200, html.encode("utf-8")
            code, raw, gz = pagecache.get(("/novcanici-admin", u.query, "vlasnik", self.lang), build_admin)
            return self._send(code, raw, gz=gz, translated=True)
        if path == "/api":   # 27.11.: docs of the public API, every logged-in user, noindex like every app page
            from ui import javniapistr
            return self._send(200, page(*javniapistr.docs_page(), path).encode("utf-8"))
        if path == "/tjedni-pregled":
            # 21.12. (tjedno, ui/pregledstr.py): the weekly text for Substack. The OWNER only, checked here before
            # anything is read; never cached. The page reads one small file; nothing is sent or posted from here
            if not self._vlasnik(path):
                body = ("<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ovu stranicu vidi samo vlasnik.</p>"
                        "<p><a href=/>← Na početnu</a></p></div>")
                return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"))
            try:
                from ui import pregledstr
                html = page(*pregledstr.page(qs), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/objave":
            # 25.12. (vlasnik: "zanimljive postove ... data driven"; ui/objavestr.py): post drafts from our own data. The
            # OWNER only, checked here before anything is read; never cached. Nothing is posted or sent from here
            if not self._vlasnik(path):
                body = ("<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ovu stranicu vidi samo vlasnik.</p>"
                        "<p><a href=/>← Na početnu</a></p></div>")
                return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"))
            try:
                from ui import objavestr
                html = page(*objavestr.page(qs), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path in ("/prijave", "/prijave.csv"):
            # 28.11. (ui/cijene.py): early-access sign-ups and B2B enquiries. The OWNER only, checked here before
            # anything is read; never cached
            from ui import cijene
            if not self._vlasnik(path):
                body = ("<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ovu stranicu vidi samo vlasnik.</p>"
                        "<p><a href=/>← Na početnu</a></p></div>")
                return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"))
            if path == "/prijave.csv":
                name, text = cijene.csv_export("b2b" if qs.get("t") == "b2b" else "cekanje")
                body = ("\ufeff" + text).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{name}"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Robots-Tag", "noindex, nofollow")
                self.end_headers()
                return self.wfile.write(body)
            try:
                html = page(*cijene.owner_page(qs), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/api-kljucevi":
            # 27.11. (ui/javniapistr.py): API keys per user. The OWNER only, checked here before anything is read; never cached
            from trade import settings as tsettings
            from ui import javniapistr
            if not tsettings.is_owner(self.user):
                body = ("<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ovu stranicu vidi samo vlasnik.</p>"
                        "<p><a href=/>← Na početnu</a></p></div>")
                return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"))
            try:
                html = page(*javniapistr.owner_page(qs), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/prijave/skup" or path.startswith("/prijave/skup/"):
            # 21.12. (paket, ui/paketstr.py): the graduation data set: its status, its files and the preview of the
            # public description. The OWNER only, checked here before anything is read; never cached; GET only.
            # Sent as it is (translated=True): the status page is Croatian, the preview has its own two languages
            from trade import settings as tsettings
            from ui import paketstr
            if not tsettings.is_owner(self.user):
                body = ("<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ovu stranicu vidi samo vlasnik.</p>"
                        "<p><a href=/>← Na početnu</a></p></div>")
                return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"), translated=True)
            try:
                ans = paketstr.owner_answer(path, qs)
            except Exception:
                return self._send(200, page("Greška", _error_html(), path).encode("utf-8"), translated=True)
            if ans[0] == "page":
                return self._send(200, page(ans[1], ans[2], path).encode("utf-8"), translated=True)
            if ans[0] == "html":
                return self._send(200, ans[1], translated=True)
            if ans[0] != "file":
                body = "<h1>Nema te datoteke</h1><div class=card><p><a href=/prijave/skup>← Skup podataka</a></p></div>"
                return self._send(404, page("Nema datoteke", body, path).encode("utf-8"), translated=True)
            self.send_response(200)
            self.send_header("Content-Type", ans[2])
            self.send_header("Content-Disposition", f'attachment; filename="{ans[3]}"')
            self.send_header("Content-Length", str(os.path.getsize(ans[1])))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            self.end_headers()
            try:
                with open(ans[1], "rb") as f:
                    for chunk in iter(lambda: f.read(65536), b""):
                        self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return None
        if path == PUMPT or path.startswith(PUMPT + "/"):
            # 25.11. (vlasnik, ui/pumptokeni.py): launches of our own pump.fun tokens. The OWNER only, checked here on the
            # server before anything is read (other admins and users 403, visitors the login); never cached, noindex
            from trade import settings as tsettings
            from ui import pumptokeni
            gledatelj = not tsettings.is_owner(self.user) and pumptokeni.is_viewer(self.user)
            if not tsettings.is_owner(self.user) and not gledatelj:
                body = ("<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ovu stranicu vidi samo vlasnik.</p>"
                        "<p><a href=/>← Na početnu</a></p></div>")
                return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"))
            if gledatelj and path == PUMPT:   # 26.11.: samo čitanje (ploča, raspored); svi POST-ovi ostaju vlasnikovi
                try:
                    html = page(*pumptokeni.view_page(), path)
                except Exception:
                    html = page("Greška", _error_html(), path)
                return self._send(200, html.encode("utf-8"))
            if gledatelj and path == PUMPT + "/csv":
                return self._send(403, b"", "text/plain")
            if path.startswith(PUMPT + "/slika/"):
                try:
                    png = pumptokeni.image_png(int(path.rsplit("/", 1)[-1]))
                except ValueError:
                    png = None
                if not png:
                    return self._send(404, b"", "text/plain")
                return self._send(200, png, "image/png")
            if path == PUMPT + "/csv":
                return self._send(200, pumptokeni.csv_bytes(), "text/csv")
            if path == PUMPT + "/ploca":   # 26.11.: nadzorna ploča za osvježavanje (samo baza, bez mreže)
                try:
                    return self._send(200, pumptokeni.dash_fragment().encode("utf-8"), cache_control="no-store")
                except Exception:
                    return self._send(500, b"", "text/plain")
            if path != PUMPT:
                return self._send(404, b"", "text/plain")
            try:
                html = page(*pumptokeni.page(qs, self.user), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/stanje":
            # 17.11. (vlasnik: "Find all of the implicit state machines in my app", stanja/): what is switched on, who
            # set it and since when + the dictionary of every status word. The OWNER only (the switches of the real
            # account), checked here on the server; built per request from a few small read-only reads, never cached.
            from ui import stanje
            if not self._vlasnik(path):
                body = ("<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ovu stranicu vidi samo vlasnik.</p>"
                        "<p><a href=/>← Na početnu</a></p></div>")
                return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"))
            try:
                html = page(*stanje.page(qs, self._vlasnik(path)), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/kol-makro" or path.startswith("/kol-makro/"):
            # 15.11. (vlasnik: "... staviti ih za sve korisnike aplikacije pod influencere, makroinfluencer i tab ...
            # osvježavati i stranice koje vide korisnici"): every logged-in user. After a macro scoring the cached
            # copies are dropped first (makroinf/web.sync), then the tab's list (a fragment the /kol tab fetches) or a
            # page through route() and pagecache like any other.
            from makroinf import web as miweb
            try:
                miweb.sync()
            except Exception:  # noqa: BLE001 - the copies then live out their own cache time
                pass
            if path == "/kol-makro/lista":
                try:
                    frag = miweb.tab_html()
                except Exception:  # noqa: BLE001
                    _error_html()   # the traceback to the log under a reference; the tab says "try again"
                    return self._send(500, b"")
                if AUTH and self.role != "admin":   # 21.12.: the mood rule (thresholds, weighting) only for an admin
                    from ui import admstrip
                    frag = admstrip.strip(frag)
                return self._send(200, frag.encode("utf-8"))
        if path == "/tokenstranica/povratne":   # 15.11.: comments and votes of a token page, for this player
            from ui import tokenstranica
            frag = tokenstranica.fb_fragment(self.user, qs.get("m", ""), qs.get("e", ""))
            return self._send(200, i18n.translate(frag).encode("utf-8"), translated=True)
        if path == "/token-provjera/ime":   # 22.12. (ui/tokenprovjere): the namesake line of a token page, looked up
            from ui import tokenprovjere    # after the page has opened; "" when there is nothing to say
            return self._send(200, tokenprovjere.dvojnik(qs.get("m", "")).encode("utf-8"), translated=True)
        if path == "/upozorenja/gumb":   # 21.12. (upozorenja): the alert button of a token page, for this player;
            import upozorenja as upz   # empty while the switch is off or the page is not for this login
            from ui import upozorenja as upzui
            frag = upzui.gumb(self.user, qs.get("m", "")) if upz.smije(self.user) else ""
            return self._send(200, frag.encode("utf-8"), translated=True)
        if path == "/upozorenja":   # 21.12. (upozorenja): the alerts page, per player, never cached, read-only
            import upozorenja as upz
            from ui import upozorenja as upzui
            if not upz.smije(self.user):
                return self._redirect("/racun", code=302)
            try:
                html = page(*upzui.page(self.user), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path in ("/obavijesti/broj", "/obavijesti"):   # 25.12. (upozorenja/centar): the bell's number and the page, per
            import upozorenja as upz                      # user, never cached; both only read
            from ui import centar as cui
            tko = self.user or self.who
            if path == "/obavijesti/broj":
                if not upz.smije_centar(tko):
                    return self._send(404, b"", "text/plain")
                return self._send(200, cui.broj_json(tko), "application/json")
            if not upz.smije_centar(tko):
                return self._redirect("/racun", code=302)
            try:
                html = page(*cui.page(tko, qs), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/pravi-trade/log":   # live order log on the Autopilot page, re-fetched every few seconds
            from ui import pravitrade
            frag = pravitrade.log_fragment(self.user)
            return self._send(200 if frag is not None else 403, (frag or "").encode("utf-8"))
        if path in ("/pravi-trade/token", "/pravi-trade/ekipa"):   # 9.11.: pop-ups, re-fetched every second while open
            from ui import pravitrade
            frag = (pravitrade.token_popup(self.user, qs.get("m", "")) if path == "/pravi-trade/token"
                    else pravitrade.crew_popup(self.user, qs.get("h", "")))
            return self._send(200 if frag is not None else 403, (frag or "").encode("utf-8"))
        if path == "/pravi-trade/preskok":
            # 10.11. (Jure): the pop-up of one skipped buy (market cap at the call, +5/+10/+15 min, now), same access
            # as the page; a failure is a 500 with no text and the pop-up says "nema svježih podataka" (POP_JS)
            from ui import pravitrade
            try:
                frag = pravitrade.skip_popup(self.user, qs.get("m", ""), qs.get("t", ""))
            except Exception:  # noqa: BLE001
                _error_html()
                return self._send(500, b"")
            return self._send(200 if frag is not None else 403, (frag or "").encode("utf-8"))
        if path in ("/pravi-trade/pozicije", "/pravi-trade/zovu", "/pravi-trade/ideje"):   # 9.11.: live fragments
            from ui import pravitrade
            fn = {"/pravi-trade/pozicije": pravitrade.positions_fragment, "/pravi-trade/zovu": pravitrade.callers_fragment,
                  "/pravi-trade/ideje": pravitrade.ideas_fragment}[path]
            frag = fn(self.user)
            return self._send(200 if frag is not None else 403, (frag or "").encode("utf-8"))
        if path == "/pravi-trade/prijedlozi":
            # 11.11. (Jure, proposals/ flag proposals G21): the card's list, polled every 150 s; owner only (403 for
            # anybody else); it only reads proposals.db (cached), a failure greys the box
            from ui import pravitrade
            try:
                frag = pravitrade.proposals_fragment(self.user)
            except Exception:  # noqa: BLE001
                _error_html()
                return self._send(500, b"")
            return self._send(200 if frag is not None else 403, (frag or "").encode("utf-8"))
        if path in ("/pravi-trade/graf", "/pravi-trade/dnevnik", "/pravi-trade/preporuke"):
            # 10.11. (Jure: graf na vrhu, dnevnik na klik, čista stranica): the header with the chart (every 45 s), the
            # open decision log (every second) and the recommendations (once, when opened); same access as the page.
            # A failure is a 500 with no text: the page greys the box and tries again, the trade loop never notices.
            from ui import pravitrade
            fn = {"/pravi-trade/graf": pravitrade.head_fragment, "/pravi-trade/dnevnik": pravitrade.dnevnik_fragment,
                  "/pravi-trade/preporuke": pravitrade.recs_fragment}[path]
            try:
                frag = fn(self.user)
            except Exception:  # noqa: BLE001
                _error_html()   # the traceback to the log under a reference; the box only greys out
                return self._send(500, b"")
            return self._send(200 if frag is not None else 403, (frag or "").encode("utf-8"))
        if path.startswith(("/pravi-trade/api/", "/pravi-trade/l/", "/pravi-trade/static/")):
            # 11.11. (Jure: Autopilot kao terminal, ui/apterm.py): the first view as JSON, the shared live tick (SSE
            # and the 5-s poll), the chart's candles, the parts loaded on scroll and the page's static files. All
            # read-only GETs with the page's access; a failure is a 500 with no text (the block greys out).
            return self._apterm(path, qs)
        if path == "/pravi-trade":
            from ui import pravitrade
            try:
                html = page(*pravitrade.page(qs, self.user), path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200, html.encode("utf-8"))
        if path == "/nas-token/launch.js":
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "nastoken_launch.js"), "rb") as f:
                return self._send(200, f.read(), "text/javascript")
        if path == "/nas-token" or path.startswith("/nas-token/"):
            from ui import nastoken
            rest = path[len("/nas-token/"):]
            try:
                res = nastoken.page(qs, self.user) if path == "/nas-token" or not rest else \
                    nastoken.strategy_page(qs, self.user) if rest == "strategija" else \
                    nastoken.project_page(int(rest), qs, self.user, self.headers.get("Host")) if rest.isdigit() else None
                html = page(*res, path) if res else page("404", "<h1>Nema te stranice</h1>", path)
            except Exception:
                html = page("Greška", _error_html(), path)
            return self._send(200 if res else 404, html.encode("utf-8"))
        if path == "/izvjestaj" or path.startswith("/izvjestaj/"):   # 26.12. (vlasnik): the morning report is gone
            return self._redirect("/pregled", code=302)
        if path == "/api/izbornik":   # 8.12. (IZBORNIK): the search list's pages only this user's role may see listed
            from ui.html import pages_extra
            out = json.dumps(pages_extra("admin" if not AUTH else self.role, not AUTH or _owner(self.user)), ensure_ascii=False)
            return self._send(200, out.encode("utf-8"), "application/json")
        if path == "/api/trazi":
            from ui import search
            out = search.api(qs.get("q", ""))
            if self.lang == "en":   # 13.11.: the search drop-down's words come from this JSON, not from the page
                out = english_search_json(out)
            return self._send(200, out.encode("utf-8"), "application/json")
        if path == "/api/pojam":
            from ui import glossarypage
            # 27.11.: only an admin gets the long "how it is computed" text of the scoring terms (ui/glossarypage)
            frag = glossarypage.fragment(qs.get("k", ""), qs.get("l", "")[:80], qs.get("t", "")[:800],
                                         full=not AUTH or self.role == "admin")
            return self._send(200, frag.encode("utf-8"))
        if path == "/api/natjecanje":
            return self._send(200, league.api().encode("utf-8"), "application/json")
        if path == "/api/prijedlog":   # 7.11.: live market cap for the picks, or the whole box rebuilt (?box=)
            from ui import prijedlog
            out = prijedlog.api(qs)
            return self._send(200, out.encode("utf-8"), "text/html" if qs.get("box") else "application/json")
        if path == "/api/paper":
            return self._send(200, paper.api(qs).encode("utf-8"), "application/json")
        if path.startswith("/api/evidence/"):
            try:
                frag = evidence.fragment(path[len("/api/evidence/"):])
            except Exception:
                frag = _error_html()
            if AUTH and self.role != "admin":   # 27.11.: the weights and formulas (adm-only) only in an admin's copy
                from ui import admstrip
                frag = admstrip.strip(frag)
            return self._send(200, frag.encode("utf-8"))
        if path in ("/tokens", "/tokens/jaki"):   # 19.11.: the old Novi / Jaki views move to the new default view
            to = tokens.redirect_for(path, qs)
            if to:
                return self._redirect(to, code=302)
        if path == "/":   # the app opens on Pregled (4.11.: one page with the most important things, then Tokeni)
            return self._redirect("/pregled" + (f"?{u.query}" if u.query else ""), code=302)
        query = canon(path, u.query)
        if (path == "/trziste" and query.startswith("v=analiza") and AUTH
                and roles.RANK.get(self.role, 0) < roles.RANK["prijatelj"]):   # 25.12.: else an empty page (PRI_DIJELOVI)
            return self._redirect("/trziste")
        key = (path, query, None)    # route() pages are the same for every user
        view = path + (f"?{query}" if query else "")
        qs = dict(parse_qsl(query))
        # the heaviest pages always in a child process, also when a visitor comes before the warm-up finished
        # (right after a deploy: built here they pushed this process to ~200 MB, 1.11.)
        heavy_page = path in HEAVY
        main_page = pagecache.is_main(key)
        if main_page and not self.asistent:
            pagecache.looked(key)
        # 9.11. 19:32: a heavy page that is in neither memory nor on disk is built in the background and the visitor
        # gets the self-refreshing "being built" page at once, instead of a request that hangs 60-180 s (Cloudflare
        # gives up at 100 s) while the child renders. 25.12.: the other pages are built here only when no copy exists;
        # behind an existing copy of a main view the child does it, below the visitors' requests
        if heavy_page:
            code, raw, gz = pagecache.get_bg(key, lambda: build_in_child(view), lambda: _building_html(path))
        else:
            code, raw, gz = pagecache.get(key, lambda: build(path, qs),
                                          refresh=(lambda: build_in_child(view)) if main_page else None,
                                          # the token page has the buy button: at most 15 minutes old, as before.
                                          # 25.12. (review): the views of Tržište that nobody warms and notifications open
                                          # 28.12.: the projects, they name a price and the days that are coming (built in 10 ms)
                                          max_age=pagecache.STALE_S if path.startswith(("/token/", "/projekti")) or view in SVJEZE else None)
        # 25.12.: every copy below is made from this one page and carries its time (pagecache.derive): it is never
        # answered for a newer page, and its age is the age of the data, not of the copying
        ts = pagecache.served()[0]
        failed = pagecache.failing(key)
        disk = key in pagecache._from_disk
        # 14.12. (val 2, spoji-trziste): a part for friends and above is cut out first, for every role below a friend
        # (an unknown role too: denied by default). The key carries it, so every copy made below (English, noadm,
        # noown, nofree) is this role group's own and none is served across roles.
        # 25.12.: the same step leaves the reader his own language's copy of the blocks that are written in both
        if code == 200 and _u_oba_jezika(path):
            pri = not AUTH or roles.RANK.get(self.role, 0) >= roles.RANK["prijatelj"]
            key = key + ("dio", "pri" if pri else "nopri", self.lang)
            code, raw, gz = pagecache.derive(key, ts, lambda c=code, r=raw, g=gz: _dio(c, r, g, pri, self.lang))
        if self.lang != "hr" and code == 200:   # English = the (pre-rendered) Croatian page translated, as fast as it
            code, raw, gz = pagecache.derive(key + (self.lang,), ts, lambda r=raw, g=gz: english(r, g, self.lang), behind=True)
            ts = pagecache.served()[0]
        # 23.12.: these copies are text edits of a finished page: behind the one build slot a visitor waited up to
        # 150 s for somebody else's heavy page although the page itself was ready
        if AUTH and self.role != "admin":   # non-admins get a copy without the adm-only parts (audit 4.11. §4.2)
            code, raw, gz = pagecache.derive(key + (self.lang, "noadm"), ts, lambda c=code, r=raw, g=gz: _no_admin(c, r, g))
        elif AUTH and not _owner(self.user):   # 25.11.: an admin who is not the owner: without the own-only parts
            code, raw, gz = pagecache.derive(key + (self.lang, "noown"), ts, lambda c=code, r=raw, g=gz: _no_owner(c, r, g))
        if AUTH and path == "/pregled" and self.role != "osnovni":   # 1.12.: the plans line only for the free role
            # 25.12.: the owner's copy apart from another admin's (their role is the same, their parts are not)
            code, raw, gz = pagecache.derive(key + (self.lang, self.role, _owner(self.user), "nofree"), ts,
                                             lambda c=code, r=raw, g=gz: _no_free(c, r, g))
        novi = self.novi                   # 28.12. (ui/ekran.py): below this line the page is this reader's own, nothing of it is stored
        pogled = ekran.NAUCENO if path == "/trziste" and ("v", "nauceno") in parse_qsl(u.query) else path
        # worked out at this visit: the stored page gives it only the frame, and what it folds or puts at the end
        svjeza = novi and (pogled in ("/pregled", ekran.NAUCENO) or (path + "/").startswith("/projekti/"))
        napomena = ""
        if code == 200 or svjeza:
            ts, before = pagecache.served()
            if not keeps_staged(path):   # every other page too: its copy can be hours old as well
                raw, gz = without_staged(raw, gz, ts, disk)
            if path == "/pregled" and novi and AUTH and not self.asistent and not _owner(self.user):
                raw, gz = with_open_real(raw, gz, "")   # 29.12.: there the line stands above everything, and what it tells and opens is the owner's
            elif path == "/pregled":
                raw, gz = with_open_real(raw, gz)
            if svjeza:
                napomena = age_note(ts, before, self.lang, self.path, failed=failed)
            else:
                raw, gz = with_age(raw, gz, ts, before, lang=self.lang, href=self.path, failed=failed)
        if novi:
            code, raw, gz = self._novi_ekran(code, raw, gz, pogled, napomena, failed)
        self._send(code, raw, gz=gz, translated=True)

    def _novi_ekran(self, code, raw, gz, path, napomena, failed):
        """28.12. (ui/danas.py, 29.12.: ui/coini.py, ui/nauceno.py): the pages that say something else in the new look; the menu around every page is _send's. napomena: how
        old the stored copy is, whose rest the first screen folds; failed: no new one could be made."""
        from ui import coini, danas, glossarypage, nauceno, novo, search
        html = lambda: (raw if raw is not None else gzip.decompress(gz)).decode("utf-8")   # noqa: E731
        try:
            if path in ("/pregled", ekran.NAUCENO):      # neither needs a copy of today's page: without one only the fold of /pregled is missing
                html, self._kad = danas.stranica(html(), self.lang, napomena=napomena, pada=failed) if path == "/pregled" else nauceno.stranica(html(), self.lang)
                return 200, html.encode("utf-8"), None
            if path == "/trziste" and code == 200:
                return code, danas.trziste(html(), self.lang).encode("utf-8"), None
            if (path + "/").startswith("/projekti/") and code == 200:
                html, self._kad = coini.stranica(html(), path, urlsplit(self.path).query, self.lang, napomena=napomena)
                return code, html.encode("utf-8"), None
            if path == "/trazi" and code == 200:         # the answers of the search are kept a minute, so the page is only put together again
                with i18n.jezik(self.lang):
                    return code, ekran.umjesto(html(), i18n.translate(search.page(dict(parse_qsl(urlsplit(self.path).query)), True)[1])).encode("utf-8"), None
            if path in ("/pojmovnik", "/vodic") and code == 200:
                return code, glossarypage.novi(html(), self.lang).encode("utf-8"), None
            if path == "/novo" and code == 200 and self.lang == "en":
                return code, novo.engleski(html()).encode("utf-8"), None
        except Exception:  # noqa: BLE001 - today's page is answered, in the new menu
            _error_html()
        return code, raw, gz

    EXPORTABLE = ("kol.db", "strat.db", "shadow.db", "paper.db", "hype.db", "league.db", "wallets.db", "tg.db", "market.db",
                  "koltest.db", "watch.db", "dugo.db")

    def _export(self, name, qs):
        """A consistent read-only copy of one database (sqlite backup API), gzipped. Needs EXPORT_KEY (env) in ?key=;
        without the env the route does not exist. 7.11.: the retro analysis (what separates +15 % from losers) runs
        offline on these copies instead of on the 2 GB server."""
        import gzip
        import sqlite3 as _sq
        import tempfile
        key = os.environ.get("EXPORT_KEY") or ""
        if not key or not hmac.compare_digest(qs.get("key", ""), key) or name not in self.EXPORTABLE:
            return self._send(404, b"nema", "text/plain")
        src = os.path.join(os.environ.get("DATA_DIR") or os.path.dirname(os.path.abspath(__file__)), name)
        if not os.path.exists(src):
            return self._send(404, b"nema baze", "text/plain")
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        try:
            a, b = _sq.connect(f"file:{src}?mode=ro", uri=True), _sq.connect(tmp.name)
            with b:
                a.backup(b, pages=4096)
            a.close()
            b.close()
            # 7.11.: streamed in 4 MB pieces; a 1.1 GB hype.db read whole into memory would take the 2 GB server down
            import zlib
            self.send_response(200)
            self.send_header("Content-Type", "application/gzip")
            self.send_header("Content-Disposition", f'attachment; filename="{name}.gz"')
            self.send_header("Cache-Control", "no-store")
            # 7.11. 10:20: this server speaks HTTP/1.0, where "Transfer-Encoding: chunked" means nothing, so Cloudflare
            # passed the chunk sizes through as part of the file (league.db.gz was "not in gzip format"). HTTP/1.0 has
            # its own way: no length, write the body, close the connection.
            self.send_header("Connection", "close")
            self.end_headers()
            comp = zlib.compressobj(3, wbits=31)
            with open(tmp.name, "rb") as f:
                while True:
                    piece = f.read(4 << 20)
                    if not piece:
                        break
                    self.wfile.write(comp.compress(piece))
            self.wfile.write(comp.flush())
            self.close_connection = True
        finally:
            try:
                os.remove(tmp.name)
            except OSError:
                pass

    def _api_v1(self, path, qs):
        """27.11.: GET /api/v1/* (ui/javniapi.handle): JSON only, 429 with Retry-After, noindex, never a traceback."""
        from ui import javniapi
        try:
            code, out, extra = javniapi.handle(path, qs, self.headers)
        except Exception as e:  # noqa: BLE001
            print(f"javniapi: {type(e).__name__}", flush=True)
            code, out, extra = 500, {"error": "temporary error, try again later"}, {}
        body = json.dumps(out, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            return

    def _mcp_auth(self):
        """True, or the (code, json) to answer: 404 while MCP_API_KEY is not set (the API does not exist), 401 on a
        wrong key."""
        from ui import mcpapi
        ok = mcpapi.authorized(self.headers.get("Authorization"))
        if ok is None:
            return 404, '{"error": "not found"}'
        if not ok:
            return 401, '{"error": "wrong or missing Authorization: Bearer <key>"}'
        return True

    def _mcp_get(self, path, qs):
        from ui import mcpapi
        a = self._mcp_auth()
        if a is not True:
            return self._send(a[0], a[1].encode("utf-8"), "application/json")
        try:
            code, out = mcpapi.answer(path, qs)
        except Exception as e:  # noqa: BLE001 - a broken part answers JSON, never a traceback page
            print(f"mcp: {path}: {type(e).__name__}: {e}", flush=True)
            code, out = 500, json.dumps({"error": f"{type(e).__name__}"})
        return self._send(code, out.encode("utf-8"), "application/json")

    def _mcp_rpc(self):
        from ui import mcpapi
        a = self._mcp_auth()
        if a is not True:
            return self._send(a[0], a[1].encode("utf-8"), "application/json")
        n = int(self.headers.get("Content-Length") or 0)
        got = (self.headers.get("Authorization") or "").strip()
        code, out = mcpapi.rpc(self.rfile.read(min(n, 200_000)), got[7:].strip() if got.lower().startswith("bearer ") else got)
        return self._send(code, out.encode("utf-8"), "application/json")

    def _mcp_post(self):
        from ui import mcpapi
        a = self._mcp_auth()
        if a is not True:
            return self._send(a[0], a[1].encode("utf-8"), "application/json")
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(min(n, 100_000)) or b"{}")
        except ValueError:
            return self._send(400, b'{"error": "body must be JSON"}', "application/json")
        code, data = mcpapi.trade_request(body)
        return self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json")

    def _send(self, code, body, ctype="text/html", gz=None, translated=False, retry_after=None, cache_control=None):
        """gzip when the browser takes it: tables shrink ~10x, which is most of a phone's wait."""
        if (body is not None and not translated and ctype == "text/html" and getattr(self, "lang", "hr") == "en"
                and not getattr(self, "_public", False)):
            # a whole page may wait a few seconds for new text (13.11.); the 1-s fragments and pop-ups never wait
            html = body.decode("utf-8")
            body = i18n.translate(html, wait=i18n.SYNC_S if html[:15].lower().startswith("<!doctype") else 0).encode("utf-8")
        if ctype == "text/html" and not getattr(self, "_public", False) and self.novi:   # 28.12.: the new menu, put in here for this one reader
            try:
                html = (body if body is not None else gzip.decompress(gz)).decode("utf-8")
                body, gz = ekran.okvir(html, unquote(urlsplit(self.path).path), getattr(self, "lang", "hr"), self._kad).encode("utf-8"), None
            except Exception:  # noqa: BLE001 - the page is answered in today's menu
                _error_html()
        if self.asistent and ctype.startswith(("text/", "application/json")):   # no key of the server in any page it reads
            from ui import asistent as asi
            body, gz = asi.redact(body if body is not None else gzip.decompress(gz)), None
        accepts = "gzip" in (self.headers.get("Accept-Encoding") or "")
        if body is None:            # cached page: only the gzipped copy is kept
            zipped = accepts
            if not zipped:
                body = gzip.decompress(gz)
        else:
            zipped = accepts and len(body) > 1024
        if zipped and gz is None:
            gz = gzip.compress(body, 5)
        out = gz if zipped else body
        self.send_response(code)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(out)))
        self.send_header("Cache-Control", cache_control or "no-store")
        if code == 503:   # 9.11. (audit P33, review): _last_copy's "try again in a minute" says so to the browser too
            self.send_header("Retry-After", str(retry_after or 60))
        self.send_header("Vary", "Accept-Encoding")
        if not getattr(self, "_index", False) and not retry_after:   # a gate 503 is "come back", not "never index"
            self.send_header("X-Robots-Tag", getattr(self, "_robots", None) or "noindex, nofollow")
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        if ctype == "text/html" and not getattr(self, "_public", False):
            self._admin_cookie()
            self._trade_cookie()
        self.end_headers()
        try:
            self.wfile.write(out)
        except (BrokenPipeError, ConnectionResetError):   # 9.11.: the 1-s pollers abort old requests; not an error
            return

    def _admin_cookie(self):
        """cb_adm=1 for admins, so cached pages show the adm-only bits (Sustav menu, spend warnings) only to them."""
        cookies = self.headers.get("Cookie") or ""
        has = "cb_adm=1" in cookies
        r = getattr(self, "role", "osnovni")
        adm = r == "admin"
        if adm and not has:
            self.send_header("Set-Cookie", f"cb_adm=1; Path=/; Max-Age={COOKIE_DAYS * 86400}; SameSite=Lax")
        elif has and not adm:
            self.send_header("Set-Cookie", "cb_adm=; Path=/; Max-Age=0; SameSite=Lax")
        # cb_nm=1: this player has no e-mail yet, every page then shows the "upiši e-mail" box (ui/html.ADMIN_JS)
        user = getattr(self, "user", None)
        nm = False
        if user:
            try:
                from league import profiles
                nm = not (profiles.get(user).get("email") or "").strip()
            except Exception:  # noqa: BLE001
                nm = False
        if nm and "cb_nm=1" not in cookies:
            self.send_header("Set-Cookie", f"cb_nm=1; Path=/; Max-Age={COOKIE_DAYS * 86400}; SameSite=Lax")
        elif not nm and "cb_nm=1" in cookies:
            self.send_header("Set-Cookie", "cb_nm=; Path=/; Max-Age=0; SameSite=Lax")
        # cb_csrf: form token for money/roles/settings POSTs; page JS copies it into a hidden _csrf field
        tok = csrf_token(self._session_value())
        if tok and f"cb_csrf={tok}" not in cookies:
            self.send_header("Set-Cookie", f"cb_csrf={tok}; Path=/; Max-Age={COOKIE_DAYS * 86400}; SameSite=Strict"
                             + _secure_flag(self.headers))
        # cb_r: the role, so cached pages hide the menu items this role cannot open (the server refuses them anyway)
        if f"cb_r={r}" not in cookies:
            self.send_header("Set-Cookie", f"cb_r={r}; Path=/; Max-Age={COOKIE_DAYS * 86400}; SameSite=Lax")

    def _forbidden(self, path, need):
        from league import roles
        body = (f"<h1>🔒 Ovo nije za tvoj račun</h1><div class=card><p>Ova stranica ili radnja traži ulogu "
                f"<b>{esc(roles.LABEL[need])}</b>. Tvoja uloga je <b>{esc(roles.LABEL.get(self.role, self.role))}</b>"
                f"<span class=mut>: {esc(roles.WHAT.get(self.role, ''))}</span></p>"
                "<p>Ako trebaš veći pristup, javi se administratoru.</p>"
                "<p><a href=/tokens>← Na tokene</a></p></div>")
        return self._send(403, page("Nemaš pristup", body, path).encode("utf-8"))

    def _trade_cookie(self):
        """cb_pt=1 for the owner and invited players: the cached menu then shows "Pravi trade" only to them
        (the page itself checks access again)."""
        has = "cb_pt=1" in (self.headers.get("Cookie") or "")
        try:
            from ui import pravitrade
            ok = pravitrade.can_view_cached(getattr(self, "user", None))
        except Exception:  # noqa: BLE001
            return
        if ok and not has:
            self.send_header("Set-Cookie", f"cb_pt=1; Path=/; Max-Age={COOKIE_DAYS * 86400}; SameSite=Lax")
        elif has and not ok:
            self.send_header("Set-Cookie", "cb_pt=; Path=/; Max-Age=0; SameSite=Lax")

    def _do_post(self):
        """/run/<job>: start an on-demand run (button on the page), then back to the page.
        /hook/kol?key=$KOL_HOOK_KEY: webhook for the KOL tracker on X (hype/sources.kol_monitor), its own key."""
        u = urlsplit(self.path)
        self._public = False
        self._set_lang()
        if u.path == "/hook/kol":
            self._kol_hook(u)
            return
        if u.path == "/hook/x":   # 5.11.: twitterapi.io filter-rule webhook (kol/xhook.py), ?key=<KOL_HOOK_KEY>
            self._x_hook(u)
            return
        if u.path == "/hook/chain":
            self._chain_hook(u)
            return
        if u.path.startswith("/api/v1/"):   # 27.11.: the public API is GET only
            self.send_response(405)
            self.send_header("Allow", "GET")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        if u.path == "/api/mcp/trade":   # 10.11.: a trade REQUEST from the MCP server; waits for the owner's tap
            return self._mcp_post()
        if u.path == "/mcp":   # 10.11.: the MCP endpoint for Grok, hosted in the app (ui/mcpapi.rpc), Bearer key
            return self._mcp_rpc()
        if u.path == "/prijava":
            return self._login_post()
        if u.path == "/registracija":
            return self._register_post()
        if u.path == "/zatrazi-pristup":
            return self._request_post()
        if u.path in ("/cekanje", "/b2b-upit") or u.path in CHECK_PATHS:   # 28.11.: public forms, every host
            return self._new_public_post(u.path)
        to = hackathon_redirect(u.path)
        if to:   # 22.12.: the README form of the removed judges' page; the typed password is dropped, never looked at
            try:   # taken off the wire only so that the answer is not lost when the connection closes
                self.rfile.read(max(0, min(int(self.headers.get("Content-Length") or 0), 4000)))
            except (ValueError, OSError):
                pass
            return self._redirect(to, code=303)
        from ui import ltcheck
        if ltcheck.is_path(u.path):   # 8.12. (Long Tail plus): the check form posts to its own page, every host
            try:   # like longtail/serve.py: "abc" must not drop the connection, "-1" must not read until the client hangs up
                n = max(0, int(self.headers.get("Content-Length") or 0))
            except ValueError:
                n = 0
            form = dict(parse_qsl(self.rfile.read(min(n, 20_000)).decode("utf-8", "replace")))
            self._public, self._index, self._robots = True, False, "noindex, nofollow"
            code, body = ltcheck.handle("POST", u.path, {}, form, self._client_ip(),
                                        self.headers.get("User-Agent") or "", "hr" if u.path.startswith("/hr/") else "en")
            return self._send(code, body)
        if on_site_host(self.headers.get("Host")):
            return self._redirect(APP_URL + self.path, code=308)
        if AUTH and not self._authorized():
            return self._send(401, login_page({}).encode("utf-8"))
        path = unquote(urlsplit(self.path).path)
        from league import roles
        need = roles.deny_post(path, self.role)
        if need:   # e.g. a basic user posting /run/wallets by hand: refused before anything starts
            print(f"uloge: odbijeno {self.who or '-'} ({self.role}) POST {path}", flush=True)
            return self._forbidden(path, need)
        gone = autopilot_gone(path, post=True)
        if gone:   # 27.11.: the removed Autopilot's forms (its public chat, the terminal's parts) do nothing
            return self._gone(*gone)
        if path.startswith("/autopilot/"):   # 10.11.: chat of the public Autopilot page (no cached page changes)
            return self._autopilot_post(path)
        if path.startswith("/tokenstranica/"):   # 15.11.: comments and votes of a token page (same rules as the chat)
            return self._tokenstranica_post(path)
        if path in ("/upozorenja/ukljuci", "/upozorenja/iskljuci"):   # 21.12. (upozorenja): no cached page changes
            return self._upozorenja_post(path)
        if path.startswith("/obavijesti/"):   # 25.12. (upozorenja/centar): small per-user marks, no cached page changes
            return self._obavijesti_post(path)
        if path == "/token-provjera/natrag":   # 22.12. (ui/tokenprovjere): quotes only, no cached page changes
            return self._natrag_post(path)
        self._promjena = path   # a run or a trade changes what the pages show: send_response forgets them (25.12.)
        origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
        same_site = not origin or urlsplit(origin).netloc == self.headers.get("Host")
        if path.startswith(CSRF_STRICT) and AUTH:
            # audit 4.11. §4.2/§14.4: an empty Origin is no longer "our site", and the form must carry the token
            same_site = bool(origin) and urlsplit(origin).netloc == self.headers.get("Host")
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(n, 600_000))
            self._body = raw
            sent = dict(parse_qsl(raw.decode("utf-8", "replace"))).get("_csrf", "")
            want = csrf_token(self._session_value())
            if not same_site or not want or not hmac.compare_digest(sent, want):
                print(f"csrf: odbijeno {self.who or '-'} POST {path} (origin={'da' if origin else 'prazan'})", flush=True)
                self.send_response(403)
                self.end_headers()
                return
        if path.startswith("/api-kljucevi/"):   # 27.11.: owner only, same site + form token (CSRF_STRICT) when AUTH
            from trade import settings as tsettings
            from ui import javniapistr
            if not tsettings.is_owner(self.user):
                return self._forbidden(path, "admin")
            if not same_site:
                self.send_response(403)
                self.end_headers()
                return
            form = dict(parse_qsl(self._read_body(200_000).decode("utf-8", "replace")))
            to, shown = javniapistr.post(path, form, self.user)
            if shown:   # a new key or a trace: rendered here, never put in an address
                return self._send(200, page(*shown, "/api-kljucevi").encode("utf-8"))
            return self._redirect(to)
        if path.startswith("/objave/"):   # 25.12.: owner only, same site + form token (CSRF_STRICT) when AUTH
            from trade import settings as tsettings
            from ui import objavestr
            if not tsettings.is_owner(self.user) or not same_site:
                return self._forbidden(path, "admin")
            form = dict(parse_qsl(self._read_body(2_000).decode("utf-8", "replace")))
            ok = objavestr.post(path, form)
            if form.get("ajax") != "1":
                return self._redirect(objavestr.PATH)
            return self._send(200 if ok else 503, b"", "text/plain")
        if path.startswith(PUMPT + "/"):   # 25.11.: owner only, same site + form token (CSRF_STRICT) when AUTH
            from trade import settings as tsettings
            if not tsettings.is_owner(self.user):
                return self._forbidden(path, "admin")
            if not same_site:
                self.send_response(403)
                self.end_headers()
                return
            from urllib.parse import parse_qs
            from ui import pumptokeni
            multi = parse_qs(self._read_body(600_000).decode("utf-8", "replace"))
            form = {k: v[-1] for k, v in multi.items()}
            form["id_list"] = multi.get("id", [])
            return self._redirect(pumptokeni.post(path, form, self.user))
        if path == "/osobe/sakrij":   # 27.11.: the owner hides a possible X link (ui/osobe.post checks the owner too)
            from trade import settings as tsettings
            from ui import osobe as uosobe
            if not tsettings.is_owner(self.user) or not same_site:
                return self._forbidden(path, "admin")
            form = dict(parse_qsl(self._read_body(10_000).decode("utf-8", "replace")))
            return self._redirect(uosobe.post(path, form, self.user))
        if same_site and path.startswith("/korisnici/"):
            from ui import userroles
            form = dict(parse_qsl(self._read_body(10_000).decode("utf-8", "replace")))
            return self._redirect(userroles.post(path, form, self.who))
        if same_site and path.startswith("/pravi-trade/"):
            from urllib.parse import parse_qs
            from ui import pravitrade
            multi = parse_qs(self._read_body(100_000).decode("utf-8", "replace"))
            form = {k: v[-1] for k, v in multi.items()}
            form["u_list"] = multi.get("u", [])
            to = pravitrade.post(path, form, self.user)
            if path in ("/pravi-trade/switch", "/pravi-trade/sellall"):
                # 10.11. (pregled): pagecache was cleared above BEFORE the switch was saved, and the public page keeps
                # "live" 30 s: forget both after it, so no page keeps saying "tradamo pravim novcem" once it is off
                try:
                    from ui import apjavno
                    apjavno.reset_cache()
                except Exception:  # noqa: BLE001
                    pass
                pagecache.clear()
            from ui import apterm
            apterm.forget_first()   # 11.11.: the terminal's next first view is built anew (a saved SL/TP shows at once)
            if self.headers.get("X-Apx-Fetch") == "1":   # ap.js (Uredi SL-TP, Kupi, DCA): the answer in place
                from json import dumps   # (do_POST imports json further down: the module name is local here)
                # 11.11.: {"to"} and, for a buy over the owner's limits, {"warn": [reasons], "title", "what"}
                return self._send(200, dumps(pravitrade.fetch_answer(to), ensure_ascii=False).encode("utf-8"),
                                  "application/json")
            return self._redirect(to)
        from ui import maknuto   # 19.11.: forms of the removed pages do nothing (invite links still work)
        g = maknuto.gone(path)
        if g:
            if g[0] == 303:
                return self._redirect(g[1])
            return self._send(410, b"", "text/plain")
        if same_site and path.startswith("/natjecanje/pozivnica/"):   # invite links (ui/register.post_invite)
            n = int(self.headers.get("Content-Length") or 0)
            form = dict(parse_qsl(self.rfile.read(min(n, 100_000)).decode("utf-8", "replace")))
            self.send_response(303)
            self.send_header("Location", league.post(path, form, self.user))
            self.end_headers()
            return
        if same_site and (path == "/nas-token/rpc" or path.endswith("/pump-tx")) and path.startswith("/nas-token/"):
            import json
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(min(n, 200_000)) or b"{}")
            except ValueError:
                body = {}
            from ui import nastoken
            code, out = nastoken.api_post(path, body if isinstance(body, dict) else {}, self.user, self.headers.get("Host"))
            return self._send(code, json.dumps(out).encode("utf-8"), "application/json")
        if same_site and path.startswith("/nas-token/"):
            n = int(self.headers.get("Content-Length") or 0)
            form = dict(parse_qsl(self.rfile.read(min(n, 20_000)).decode("utf-8", "replace")))
            from ui import nastoken
            return self._redirect(nastoken.post(path, form, self.user))
        if same_site and path.startswith("/postavke/"):
            return self._settings_post(path)
        if same_site and path.startswith("/zahtjevi/"):
            from ui import landing
            form = dict(parse_qsl(self._read_body(10_000).decode("utf-8", "replace")))
            return self._redirect(landing.admin_post(path, self.user, form))
        if same_site and path == "/paper/izlaz":  # sell an open demo position by hand
            n = int(self.headers.get("Content-Length") or 0)
            form = dict(parse_qsl(self.rfile.read(min(n, 10_000)).decode("utf-8", "replace")))
            return self._redirect(paper.post(path, form, self.user))
        if not path.startswith("/run/") or not same_site:
            self.send_response(403)
            self.end_headers()
            return
        name = path[len("/run/"):]
        jobs.start(name)
        self.send_response(303)
        self.send_header("Location", f"/{name}#run")
        self.end_headers()

    def _read_body(self, limit):
        """POST body, once: the CSRF check may already have read it."""
        if getattr(self, "_body", None) is not None:
            return self._body[:limit]
        n = int(self.headers.get("Content-Length") or 0)
        self._body = self.rfile.read(min(n, limit))
        return self._body

    def _session_value(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return ""

    def _kol_hook(self, u):
        from kol import store as kstore
        key = kstore.hook_key()
        got = self.headers.get("X-Hook-Key") or dict(parse_qsl(u.query)).get("key", "")  # xquik cannot set headers
        if not key or not hmac.compare_digest(got, key):
            self.send_response(404)
            self.end_headers()
            return
        n = int(self.headers.get("Content-Length") or 0)
        try:
            import json
            from hype import sources
            sources.ingest_kol_event(json.loads(self.rfile.read(min(n, 1_000_000)) or b"{}"),
                                     os.path.join(os.path.dirname(os.path.abspath(__file__)), "hype.db"))
            self.send_response(204)
        except Exception:
            self.send_response(400)
        self.end_headers()

    def _x_hook(self, u):
        from kol import store as kstore, xhook
        key = kstore.hook_key()
        got = self.headers.get("X-Hook-Key") or dict(parse_qsl(u.query)).get("key", "")
        if not key or not hmac.compare_digest(got, key):
            self.send_response(404)
            self.end_headers()
            return
        n = int(self.headers.get("Content-Length") or 0)
        try:
            import json
            xhook.ingest(json.loads(self.rfile.read(min(n, 2_000_000)) or b"{}"))
            self.send_response(200)
        except Exception as e:  # noqa: BLE001
            print(f"xhook: {type(e).__name__}: {e}", flush=True)
            self.send_response(400)
        self.end_headers()

    def _chain_hook(self, u):
        """/hook/chain (Authorization: <chain key>): Helius enhanced webhook with swaps of the KOL wallets (kol/chainwatch.py)."""
        from kol import chainwatch, store as kstore
        key = kstore.chain_key()
        got = self.headers.get("Authorization") or ""     # Helius authHeader; ?key= in the URL is ignored (4.11.)
        if not key or not hmac.compare_digest(got, key):
            self.send_response(401)
            self.end_headers()
            return
        n = int(self.headers.get("Content-Length") or 0)
        try:
            import json
            payload = json.loads(self.rfile.read(min(n, 5_000_000)) or b"[]")
            try:   # Helius bills every delivered event (1 credit), so the meter must see them too
                from usage import meter
                meter.helius_webhook(len(payload) if isinstance(payload, list) else 1)
            except Exception:
                pass
            chainwatch.ingest(payload, os.path.join(os.path.dirname(os.path.abspath(__file__)), "hype.db"))
            self.send_response(200)
        except Exception as e:  # noqa: BLE001
            # 27.11.: 200 anyway: a 400 makes Helius deliver the same events again, and every delivery is billed
            print(f"chain hook: {type(e).__name__}: {e}", flush=True)
            self.send_response(200)
        self.end_headers()

    def _login(self, qs):
        """/prijava: login form. A logged-in player goes on to Pregled unless switching (?kao=<name>)."""
        if self.user and self.user != qs.get("kao") and not qs.get("next"):
            return self._redirect("/pregled")
        return self._send(200, login_page(qs).encode("utf-8"))

    def _login_post(self):
        n = int(self.headers.get("Content-Length") or 0)
        form = dict(parse_qsl(self.rfile.read(min(n, 10_000)).decode("utf-8", "replace")))
        ok, player = check_password(form.get("name", ""), form.get("pw", ""))
        if not ok:
            time.sleep(1)   # slows down guessing
            return self._send(401, login_page({"next": form.get("next", "/"), "kao": form.get("name", "")},
                                              "Pogrešno ime ili lozinka.").encode("utf-8"))
        secure = _secure_flag(self.headers)
        viewer = VIEWER if not player and VIEWER_PASS and form.get("name", "").strip().lower() == VIEWER.lower() else ""
        _note_visit(player or viewer, "/prijava")   # 19.11.: a login is a visit
        cookie = (f"{COOKIE}={make_cookie(player or viewer)}; Max-Age={COOKIE_DAYS * 86400}; Path=/; HttpOnly; "
                  f"SameSite=Lax{secure}")
        cookies = [cookie]
        if player:   # the language chosen in ⚙️ Postavke follows the player to a new device
            from league import profiles
            lang = profiles.get(player).get("lang")
            if lang in ("hr", "en"):
                cookies.append(self._lang_cookie(lang))
        return self._redirect(_safe_next(form.get("next", "/")), cookie=cookies)

    def _lang_cookie(self, lang):
        secure = _secure_flag(self.headers)
        return f"{i18n.COOKIE}={lang}; Max-Age={400 * 86400}; Path=/; SameSite=Lax{secure}"

    def _lang_switch(self, qs):
        """/jezik?l=en: switch the app language (cookie + the player's settings), back to the page you were on."""
        lang = qs.get("l") if qs.get("l") in ("hr", "en") else "hr"
        if self.user:
            try:
                from league import profiles
                profiles.set_lang(self.user, lang)
            except Exception:
                pass
        nxt = qs.get("next")
        if not nxt:
            ref = urlsplit(self.headers.get("Referer") or "")
            nxt = (ref.path + (f"?{ref.query}" if ref.query else "")) if ref.netloc == self.headers.get("Host") else "/"
        if lang == "en":
            i18n.seed()   # first English visitor: queue the whole app for translation (no-op once done)
        return self._redirect(_safe_next(nxt or "/"), cookie=self._lang_cookie(lang))

    def _avatar(self, file):
        from league import profiles
        p = profiles.avatar_path(file.split("?")[0])
        if not p:
            return self._send(404, b"", "image/jpeg")
        with open(p, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, max-age=604800")
        self.end_headers()
        self.wfile.write(body)

    def _settings_post(self, path):
        """⚙️ Postavke forms. A password change or "log out everywhere" gives this device a fresh login."""
        from ui import settings
        form = dict(parse_qsl(self._read_body(600_000).decode("utf-8", "replace")))
        kind = user_kind(self.user)
        loc, extra = settings.post(path, form, self.user, kind, lambda u, pw: check_password(u, pw)[1] == u)
        msg = loc.split("err=", 1)[1].split("#")[0] if "err=" in loc else "ok"
        print(f"postavke: {self.user} {path[len('/postavke/'):]} -> {unquote(msg)[:120]}", flush=True)
        pagecache.changed(main=False)   # 25.12.: his own settings are on none of the main screens
        secure = _secure_flag(self.headers)
        if extra == "relogin":
            cookie = (f"{COOKIE}={make_cookie(self.user)}; Max-Age={COOKIE_DAYS * 86400}; Path=/; HttpOnly; "
                      f"SameSite=Lax{secure}")
            return self._redirect(loc, cookie=cookie)
        if extra == "logout":
            return self._redirect(loc, cookie=f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax")
        return self._redirect(loc)

    def _register_post(self):
        """Invite link form: makes the player, logs them in and opens Pregled (19.11.: no competition page)."""
        from ui import register
        n = int(self.headers.get("Content-Length") or 0)
        form = dict(parse_qsl(self.rfile.read(min(n, 10_000)).decode("utf-8", "replace")))
        self._set_lang()   # 23.12.: an invited person who came in English (/jezik?l=en) reads the reason in English too
        name, err = register.post(form, list(PLAYERS_NAMES()) + [VIEWER])
        if err:
            time.sleep(1)   # slows down guessing invite links
            return self._send(400, register.page_html({"k": form.get("k", ""), "name": form.get("name", ""),
                                                          "email": form.get("email", "")}, err, self.novi)
                              .encode("utf-8"))
        if self.lang == "en":   # and keeps it on every device
            try:
                from league import profiles
                profiles.set_lang(name, "en")
            except Exception:  # noqa: BLE001  the cookie still holds
                pass
        pagecache.changed(main=False)
        _note_visit(name, "/registracija")   # 19.11.: registering is a visit
        secure = _secure_flag(self.headers)
        cookie = (f"{COOKIE}={make_cookie(name)}; Max-Age={COOKIE_DAYS * 86400}; Path=/; HttpOnly; "
                  f"SameSite=Lax{secure}")
        from urllib.parse import quote
        return self._redirect("/pregled", cookie=cookie)

    def _request_post(self):
        """'Zatraži pristup' on the public page: stored for the organiser (/zahtjevi)."""
        from ui import landing
        n = int(self.headers.get("Content-Length") or 0)
        form = dict(parse_qsl(self.rfile.read(min(n, 10_000)).decode("utf-8", "replace")))
        ip = (self.headers.get("X-Forwarded-For") or self.client_address[0] or "").split(",")[0].strip()
        ok, err = landing.submit(form, ip)
        lang = "en" if form.get("lang") == "en" else "hr"
        if not ok:
            err = landing.ERR_EN.get(err, err) if lang == "en" else err
            return self._send(400, landing.page_html({}, err=err, form=form, lang=lang).encode("utf-8"))
        return self._redirect(("/" if lang == "en" else "/hr") + "?poslano=1#forma")

    def _client_ip(self):
        return (self.headers.get("X-Forwarded-For") or self.client_address[0] or "").split(",")[0].strip()

    def _longtail_sample(self):
        """8.12. (HK-LISTA, ui/longtailpub.sample_tsv): one past UTC day of graduations as the judges' list, read only.
        text/plain, noindex, nofollow, public for an hour; a missing, empty or unreadable store is a 503 sentence."""
        self._public, self._index, self._robots = True, False, "noindex, nofollow"
        try:
            from ui import longtailpub
            code, body = longtailpub.sample_tsv()
        except Exception as e:  # noqa: BLE001 - the list is "not available", never a 500
            print(f"sample.tsv: {type(e).__name__}: {e}"[:200], flush=True)
            code, body = 503, b"The sample list is not available right now, please try again later.\n"
        return self._send(code, body, "text/plain", cache_control="public, max-age=3600" if code == 200 else None)

    def _longtail_data(self, path):
        """9.12. (LT2, longtail/lt2.data_answer): the tracker's numbers as JSON and CSV, built from the pages' cached
        summary (no database on a request). noindex, nofollow, readable from any origin, public for ten minutes; a
        per-visitor limit in memory answers 429 with Retry-After; no data yet is a 503, never a 500."""
        from longtail import lt2

        def summary():
            from ui import longtailpub
            return longtailpub.summary()
        code, body, headers = lt2.data_answer(path, self._client_ip(), summary)
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            return

    def _new_public(self, path, qs):
        """28.11.: /hr/cijene, /pricing, /hr/provjeri-influencera, /check-influencer, /hr/metodologija, /methodology
        (ui/cijene, ui/provjeri, ui/metodologija); the older addresses move there with a 301."""
        from ui import naslovnica
        if path in NEW_ALIASES:
            to = naslovnica.ALIASES[path]
            return self._redirect(to + (f"?{urlencode(qs)}" if qs else ""), code=301)
        self._public = True
        lang = "en" if not path.startswith("/hr/") else "hr"
        from ui import seoindex
        self._index = seoindex.indexable(path)
        if not self._index:
            self._robots = "noindex, follow"
        if path in naslovnica.PATHS["pricing"]:
            from ui import cijene
            html = cijene.page(lang, qs)
        elif path in naslovnica.PATHS["method"]:
            from ui import metodologija
            html = metodologija.page(lang)
        else:
            from ui import provjeri
            html = provjeri.page(lang, provjeri.DAILY - provjeri.used(self._cookie(provjeri.COOKIE), self._client_ip()))
        from ui import public
        return self._send(200, public.policy(path, html).encode("utf-8"))

    def _cookie(self, name):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name and re.fullmatch(r"[0-9a-f]{32}", v):
                return v
        return None

    def _new_public_post(self, path):
        """28.11.: the public forms: early access / weekly report (/cekanje), B2B (/b2b-upit), one free check."""
        n = int(self.headers.get("Content-Length") or 0)
        form = dict(parse_qsl(self.rfile.read(min(n, 20_000)).decode("utf-8", "replace")))
        ip = self._client_ip()
        self._public = True
        self._index = False
        self._robots = "noindex"
        from ui import naslovnica
        if path in CHECK_PATHS:
            from ui import provjeri
            lang = "hr" if path.startswith("/hr/") else "en"
            vid = self._cookie(provjeri.COOKIE)
            cookie = None
            if not vid:
                vid = provjeri.new_cookie_id()
                cookie = (f"{provjeri.COOKIE}={vid}; Max-Age={365 * 86400}; Path=/; HttpOnly; SameSite=Lax"
                          f"{_secure_flag(self.headers)}")
            html = provjeri.check(lang, form, vid, ip).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Robots-Tag", "noindex")
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            return self.wfile.write(html)
        from ui import cijene
        lang = "en" if form.get("lang") == "en" else "hr"
        if path == "/b2b-upit":
            ok, code = cijene.submit_b2b(form, ip)
            if ok:
                return self._redirect(naslovnica.href("pricing", lang) + "?upit=ok#b2b")
            return self._send(400, cijene.page(lang, {}, form, cijene.err_text(code, lang), "b2b").encode("utf-8"))
        ok, code = cijene.submit(form, ip)
        weekly = form.get("plan") == "tjedni"
        if ok:
            return self._redirect(naslovnica.href("home", lang) + "?prijava=ok#pristup" if weekly else
                                  naslovnica.href("pricing", lang) + "?prijava=ok#cekanje")
        err = cijene.err_text(code, lang)
        if weekly:
            from ui import landing
            return self._send(400, landing.page_html({}, err=err, form=form, lang=lang).encode("utf-8"))
        return self._send(400, cijene.page(lang, {}, form, err, "cekanje").encode("utf-8"))

    def _gone(self, kind, lang):
        """410 of a removed Autopilot address: the simple page (a public one) or an empty body (a fragment / form)."""
        from ops import autopilot_off
        self._index = False
        self._robots = "noindex"
        self._public = True
        if kind == "page":
            return self._send(410, autopilot_off.gone_html(lang).encode("utf-8"), cache_control="public, max-age=3600")
        return self._send(410, b"", "text/plain")

    def _autopilot(self, path, qs, ok):
        """10.11. (Jure): /autopilot is readable without a login on every host. A visitor gets it in a light public
        frame (English at /autopilot through ui/i18n, Croatian at /hr/autopilot); a logged-in player gets it inside the app, where the chat
        form and +1 work. /autopilot/chat is the message list alone, re-fetched by the page every 15 s."""
        from ui import apjavno
        if ok and path in (apjavno.PATH_EN, apjavno.PATH_HR):   # inside the app the language is the player's own setting
            return self._redirect(apjavno.PATH)
        if not ok and qs.get("prijava") == "1":   # "Prijavi se" on the public copy: only a visitor needs the form
            return self._redirect("/prijava?next=" + apjavno.PATH)
        # 19.11. (vlasnik 13.11.: every public page in Croatian and English; he shows the site to foreigners): the public
        # site's scheme, "/autopilot" = English (canonical, x-default), "/hr/autopilot" = Croatian; the old English
        # address moves for good, and a visitor whose cookie says hr is sent from the English address to the Croatian one
        if not ok and path == apjavno.PATH_EN:
            return self._redirect(apjavno.PATH + (f"?{urlencode(qs)}" if qs else ""), code=301)
        if not ok and path == apjavno.PATH and self.lang == "hr" and _has_lang_cookie(self.headers.get("Cookie")):
            return self._redirect(apjavno.PATH_HR + (f"?{urlencode(qs)}" if qs else ""), code=302)
        user = self.user if ok else None
        if ok:
            lang = self.lang
        elif path in (apjavno.CHAT_PATH, apjavno.LIVE_PATH):
            lang = "hr" if qs.get("l") == "hr" else "en"
        else:
            lang = "hr" if path == apjavno.PATH_HR else "en"
        self._public = not ok   # a visitor gets no app cookies; a player's copy carries the form token cookie
        # 10.11. (Jure: "da", u Google): the visitor's copy of the page is indexable; the chat fragment and the in-app copy are not
        from ui import seoindex
        self._index = not ok and path in (apjavno.PATH, apjavno.PATH_HR) and seoindex.indexable(path)
        try:
            if path == apjavno.CHAT_PATH:
                html = apjavno.chat_fragment(user, qs)
            elif path == apjavno.LIVE_PATH:   # 10.11.: the live parts, re-fetched every 15 s by the page (not indexed)
                self._index = False
                html = apjavno.live_fragment(lang)
            elif ok:
                html = page(*apjavno.page(qs, user, lang, logged_in=True), path)
            else:
                html = apjavno.guest_html(qs, lang)
        except Exception:
            err = _error_html()   # the traceback goes to the server log, never to the page
            html = page("Greška", err, path) if ok else f"<!doctype html><meta charset=utf-8><title>Greška</title>{err}"
            return self._send(500, html.encode("utf-8"))
        i18n.LANG.set(lang)
        wait = i18n.SYNC_S if html[:15].lower().startswith("<!doctype") else 0   # 13.11.: whole pages only
        return self._send(200, i18n.translate(html, wait=wait).encode("utf-8"), translated=True)

    def _autopilot_post(self, path):
        """Chat of /autopilot (message, +1, hide a message): logged-in players only, with a same-site Origin and the
        form token, as strict as the money forms (CSRF_STRICT). It sits before pagecache.clear() because a chat line
        changes no cached page. ajax=1 (the page script): the answer is the refreshed message list, not a redirect."""
        from ui import apjavno
        form = dict(parse_qsl(self._read_body(20_000).decode("utf-8", "replace")))
        origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
        same_site = urlsplit(origin).netloc == self.headers.get("Host") if origin else not AUTH
        want = csrf_token(self._session_value())
        token_ok = not AUTH or bool(want) and hmac.compare_digest(form.get("_csrf", "").encode(), want.encode())
        if not same_site or not token_ok:
            print(f"csrf: odbijeno {self.who or '-'} POST {path} (origin={'da' if origin else 'prazan'})", flush=True)
            self.send_response(403)
            self.end_headers()
            return
        if form.get("ajax") != "1":
            return self._redirect(apjavno.post(path, form, self.user))
        ok, code = apjavno.act(path, form, self.user)
        frag = apjavno.chat_fragment(self.user, {}, err="" if ok else code)
        return self._send(200, i18n.translate(frag).encode("utf-8"), translated=True)

    def _tokenstranica_post(self, path):
        """Comments and votes of a token page (ui/tokenstranica.fb_post): logged-in players only, a same-site Origin and
        the form token, like the Autopilot chat. ajax=1: the refreshed box; else back to the token page."""
        from ui import tokenstranica
        form = dict(parse_qsl(self._read_body(20_000).decode("utf-8", "replace")))
        origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
        same_site = urlsplit(origin).netloc == self.headers.get("Host") if origin else not AUTH
        want = csrf_token(self._session_value())
        token_ok = not AUTH or bool(want) and hmac.compare_digest(form.get("_csrf", "").encode(), want.encode())
        if not same_site or not token_ok:
            print(f"csrf: odbijeno {self.who or '-'} POST {path} (origin={'da' if origin else 'prazan'})", flush=True)
            self.send_response(403)
            self.end_headers()
            return
        ok, code, mint = tokenstranica.fb_post(path, form, self.user)
        mint = mint if re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", mint or "") else ""
        if form.get("ajax") != "1":
            return self._redirect((f"/token/{mint}" if mint else "/tokens") + ("" if ok else f"?e={quote(code)}")
                                  + "#povratne")
        frag = tokenstranica.fb_fragment(self.user, mint, "" if ok else code)
        return self._send(200, i18n.translate(frag).encode("utf-8"), translated=True)

    def _natrag_post(self, path):
        """The cost line of a token page (ui/tokenprovjere.natrag): two free price quotes, never a
        transaction. Logged-in only, a same-site Origin and the form token, like the token page's forms, so no other
        site can use up a visitor's quotes. ajax=1: the answer alone; else a small page with it."""
        from ui import tokenprovjere
        form = dict(parse_qsl(self._read_body(2_000).decode("utf-8", "replace")))
        origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
        same_site = urlsplit(origin).netloc == self.headers.get("Host") if origin else not AUTH
        want = csrf_token(self._session_value())
        token_ok = not AUTH or bool(want) and hmac.compare_digest(form.get("_csrf", "").encode(), want.encode())
        if not same_site or not token_ok:
            print(f"csrf: odbijeno {self.who or '-'} POST {path} (origin={'da' if origin else 'prazan'})", flush=True)
            self.send_response(403)
            self.end_headers()
            return
        frag = tokenprovjere.natrag(form, self.who)
        if form.get("ajax") != "1":
            frag = page("Token", tokenprovjere.CSS + f"<div class=tkx>{frag}</div>", "/tokens")
        return self._send(200, frag.encode("utf-8"), translated=True)

    def _obrazac(self, path):
        """The small form of a per-user page, or None after a 403: a same-site Origin and the form token are required."""
        form = dict(parse_qsl(self._read_body(2_000).decode("utf-8", "replace")))
        origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
        same_site = urlsplit(origin).netloc == self.headers.get("Host") if origin else not AUTH
        want = csrf_token(self._session_value())
        token_ok = not AUTH or bool(want) and hmac.compare_digest(form.get("_csrf", "").encode(), want.encode())
        if same_site and token_ok:
            return form
        print(f"csrf: odbijeno {self.who or '-'} POST {path} (origin={'da' if origin else 'prazan'})", flush=True)
        self.send_response(403)
        self.end_headers()
        return None

    def _obavijesti_post(self, path):
        """The four forms of the notification centre (ui/centar.post): 404 while it is off or not for this login. ajax=1: an
        empty 200 (503 when the database is busy); else back to the page."""
        import upozorenja as upz
        from ui import centar as cui
        tko = self.user or self.who
        if path not in cui.POSTS or not upz.smije_centar(tko):
            return self._send(404, b"", "text/plain")
        form = self._obrazac(path)
        if form is None:
            return
        ok, natrag = cui.post(path, form, tko)
        if form.get("ajax") != "1":
            return self._redirect(natrag)
        return self._send(200 if ok else 503, b"", "text/plain")

    def _upozorenja_post(self, path):
        """The two forms of the alerts (ui/upozorenja.post): 404 while the switch is off or the page is not for this
        login; else a same-site Origin and the form token, like the token page's forms. ajax=1: the refreshed
        button; else back to the alerts page."""
        import upozorenja as upz
        from ui import upozorenja as upzui
        if not upz.smije(self.user):
            return self._send(404, b"", "text/plain")
        form = self._obrazac(path)
        if form is None:
            return
        ok, kod, mint = upzui.post(path, form, self.user)
        if form.get("ajax") != "1":
            return self._redirect(upzui.PATH + ("" if ok else f"?e={quote(kod)}"))
        return self._send(200, upzui.gumb(self.user, mint, "" if ok else kod).encode("utf-8"), translated=True)

    def _token_icon(self, path):
        """GET /img/t/<mint>.webp: the token's icon, small and from our own address (fetched once, kept on disk), or
        the initials placeholder; never an empty hole (ui/tokenicons.get)."""
        from ui import tokenicons
        m = tokenicons.ROUTE.match(path)
        if not m:
            return self._send(404, b"", "text/plain")
        try:
            code, headers, body = tokenicons.get(m.group(1))
        except Exception:  # noqa: BLE001 - the initials, briefly, instead of a broken image
            _error_html()
            code, headers, body = 200, {"Content-Type": "image/svg+xml", "Cache-Control": "public, max-age=60"}, \
                tokenicons.placeholder(m.group(1))
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            return None
        return None

    def _static(self, name, folder=None, plain=r"[a-z0-9\-]+\.(jpg|png|webp)", keep="public, max-age=86400"):
        """Screenshots of the public page and (28.12.) the font of the new look: only plain file names from one folder, ui/static/landing."""
        from ui import landing
        if not re.fullmatch(plain, name):
            return self._send(404, b"")
        fp = os.path.join(folder or landing.STATIC, name)
        if not os.path.isfile(fp):
            return self._send(404, b"")
        with open(fp, "rb") as f:
            body = f.read()
        ctype = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "woff2": "font/woff2"}[name.rsplit(".", 1)[1]]
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", keep)
        self.end_headers()
        self.wfile.write(body)

    def _apterm(self, path, qs):
        """GET /pravi-trade/api/{first,tick,candles,pnl-days,portfelj,stream}, /pravi-trade/l/<part>, /pravi-trade/static/<file>
        (ui/apterm.py). Same access as the page (403 for anybody else); nothing here writes or trades."""
        from ui import apterm
        user = getattr(self, "user", None)
        if path.startswith("/pravi-trade/static/"):
            asset = apterm.static_asset(path[len("/pravi-trade/static/"):])
            if not asset:
                return self._send(404, b"", "text/plain")
            raw, gz, ctype, ver = asset
            zipped = "gzip" in (self.headers.get("Accept-Encoding") or "")
            out = gz if zipped else raw
            self.send_response(200)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(out)))
            # the page links the file with ?v=<hash of its content>: a new deploy is a new address, so a year is safe
            self.send_header("Cache-Control", "private, max-age=31536000, immutable" if qs.get("v") == ver else "no-cache")
            self.send_header("ETag", f'"{ver}"')
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            if zipped:
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            try:
                return self.wfile.write(out)
            except (BrokenPipeError, ConnectionResetError):
                return None
        if path == "/pravi-trade/api/stream":
            return self._ap_stream(qs)
        try:
            if path == "/pravi-trade/api/first":
                body, ctype = (apterm.first_json(user, qs.get("m", ""), with_html=qs.get("html") == "1",
                                                 sym=qs.get("s", ""), fresh=qs.get("fresh") == "1"), "application/json")
                if body and self.lang == "en" and qs.get("html") == "1":   # 13.11.: its tables are HTML inside JSON
                    body = english_json_html(body)
            elif path == "/pravi-trade/api/tick":
                body, ctype = apterm.tick_json(user, qs.get("m", "")), "application/json"
            elif path == "/pravi-trade/api/token":   # 11.11.: the name of the address in the buy panel's Token field
                d = apterm.token_info(user, qs.get("q", ""))
                body, ctype = (None if d is None else json.dumps(d, ensure_ascii=False)), "application/json"
            elif path == "/pravi-trade/api/candles":
                d = apterm.candles_data(user, qs.get("m", ""), qs.get("tf", "5m"), qs.get("u", "mc"))
                body, ctype = (None if d is None else json.dumps(d, separators=(",", ":"))), "application/json"
            elif path in ("/pravi-trade/api/pnl-days", "/pravi-trade/api/portfelj"):   # 11.11.: read-only, cached
                fn = apterm.pnl_days if path.endswith("pnl-days") else apterm.portfelj
                d = fn(user, qs.get("m", "live"), qs.get("d", "30"))
                body, ctype = (None if d is None else json.dumps(d, ensure_ascii=False, separators=(",", ":"))), "application/json"
            elif path.startswith("/pravi-trade/l/"):
                name = path[len("/pravi-trade/l/"):]
                body, ctype = apterm.lazy(name, user, qs), "text/html"
                if body == "" and name not in apterm.LAZY:   # 11.11.: "" of a known part = nothing to show now (200)
                    return self._send(404, b"", "text/plain")
            else:
                return self._send(404, b"", "text/plain")
        except Exception:  # noqa: BLE001
            _error_html()   # the traceback to the log under a reference; the block only greys out
            return self._send(500, b"", "text/plain")
        if body is None:
            return self._send(403, b"", "text/plain")
        return self._send(200, body.encode("utf-8"), ctype)

    def _ap_stream(self, qs):
        """GET /pravi-trade/api/stream: Server-Sent Events of the shared live tick (ui/apterm.stream). At most
        apterm.STREAM_MAX at once (each holds one thread of this server); one more gets 503 and the browser polls
        /pravi-trade/api/tick every 5 s instead. A stream ends after apterm.STREAM_MAX_S (the browser reconnects)."""
        from ui import apterm
        if not apterm.can_view(getattr(self, "user", None)):
            return self._send(403, b"", "text/plain")
        if not apterm.stream_slot():
            self.send_response(503)
            self.send_header("Retry-After", str(apterm.POLL_S))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        try:
            self.send_response(200)
            for k, v in apterm.STREAM_HEADERS:
                self.send_header(k, v)
            self.end_headers()
            for chunk in apterm.stream(qs.get("m", ""), alive=lambda: not _peer_gone(self.connection)):
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass   # the viewer left: the slot is freed below
        finally:
            apterm.stream_release()
        return None

    def _redirect(self, location, cookie=None, code=303):
        self.send_response(code)
        self.send_header("Location", location)
        for c in ([cookie] if isinstance(cookie, str) else cookie or []):
            self.send_header("Set-Cookie", c)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _authorized(self):
        """A player's own name + password sets self.user; the shared UI_PASSWORD (any name) lets in without one."""
        if self.asistent:   # set by _asistent_gate for this request; a cookie sent next to the key is not looked at
            return True
        self.user = self.who = None
        self.role = "osnovni"
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                ok, player = cookie_user(v)
                if ok:
                    self.user = player
                    self.who = player or _cookie_name(v)
                    self.role = role_of(self.who)
                    _note_visit(self.who, getattr(self, "path", ""))
                    return True
        h = self.headers.get("Authorization", "")   # old browser password box still works
        if not h.startswith("Basic "):
            return False
        try:
            name, _, pw = base64.b64decode(h[6:]).decode().partition(":")
        except Exception:
            return False
        ok, self.user = check_password(name, pw)
        if ok:
            self.who = self.user or (VIEWER if VIEWER_PASS and name.strip().lower() == VIEWER.lower() else None)
            self.role = role_of(self.who)
            _note_visit(self.who, getattr(self, "path", ""))
        return ok

    def log_message(self, fmt, *args):
        if self.server.verbose:
            super().log_message(fmt, *args)


def _peer_gone(sock):
    """True when the browser has closed an SSE connection: it never sends anything after its GET, so a readable socket
    that peeks 0 bytes is a closed one (ui/apterm.stream asks this before every tick)."""
    import select
    import socket
    try:
        r, _w, _x = select.select([sock], [], [], 0)
        return bool(r) and sock.recv(1, socket.MSG_PEEK) == b""
    except (OSError, ValueError, TypeError):
        return True


# 27.11. (vlasnik: "Ugasi Autopilot ... uklanja se potpuno"; ops/autopilot_off): with AUTOPILOT_OFF (default) the public
# Autopilot pages answer 410 with a simple page, their chat and live parts 410 empty; of /pravi-trade only the owner's
# minimal page (ui/pravitrade.page_min) and its forms stay: every polled fragment of the old terminal is 410 empty.
AUTOPILOT_PAGES = ("/autopilot", "/en/autopilot", "/hr/autopilot")
PRAVI_KEEP = ("/pravi-trade",)


def autopilot_gone(path, post=False):
    """None, or ("page" | "empty", lang) for a removed Autopilot address while ops/autopilot_off is on. POSTs to
    /pravi-trade/* stay (the owner's buy, sell, Prodaj sve, kill switch: post() lets only him in)."""
    from ops import autopilot_off
    if not autopilot_off.on():
        return None
    if path in AUTOPILOT_PAGES:
        return ("page", "hr" if path.startswith("/hr/") else "en")
    if path.startswith("/autopilot/"):
        return ("empty", "en")
    if not post and path.startswith("/pravi-trade/") and path not in PRAVI_KEEP:
        return ("empty", "hr")
    return None


def background_threads():
    """[(thread name, target, kwargs)] of the Pravi trade threads main() starts next to the competition loops.
    10.11. (Jure: MC u trenutku poziva i pomak u 5/10/15 min bez čekanja na svijeće): live samples of the skips;
    10.11. (Jure: "DCA ide ručno, granice postavljam ručno"): the owner's dokup orders, watched every second.
    27.11. (ops/autopilot_off): with the Autopilot removed the skip sampler does not start at all and the owner's
    orders (his manual buying, kept) are watched every DCA_S (15 s)."""
    from ops import autopilot_off
    from ui import pravitrade as _pt
    if autopilot_off.on():
        return [("dca-nalozi", _pt.dca_loop, {"every": autopilot_off.DCA_S})]
    return [("preskoceni-uzivo", _pt.skip_sampler_loop, {}), ("dca-nalozi", _pt.dca_loop, {})]


def _bind(host, port):
    """Take the port over from deploy_wait.py (the funny deploy page that holds it while we load): tell it to let
    go, then retry the bind for a few seconds instead of failing on "address in use"."""
    wait_flag = os.environ.get("DEPLOY_WAIT_FLAG", "/tmp/memesonar-ui-starting")
    try:
        open(wait_flag, "w").close()
    except OSError:
        pass
    ThreadingHTTPServer.allow_reuse_address = True
    for i in range(200):
        try:
            return ThreadingHTTPServer((host, port), Handler)
        except OSError:
            if i == 199:
                raise
            time.sleep(0.05)


def main(argv=None):
    try:   # 10.11. (Jure): errors go to Sentry (ops/sentry.py); a no-op without SENTRY_DSN, never stops the start
        from ops import sentry
        sentry.init("ui")
    except Exception as e:  # noqa: BLE001
        print(f"sentry: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8050)
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--render", metavar="PATH", help="ispiši jednu stranicu na stdout i izađi (za build_in_child)")
    a = p.parse_args(argv)
    from ui import data as ui_data
    ui_data.SHARED = True   # 25.12.: sums over whole tables are shared by the page builds (server and child)
    if a.render:
        p, _, q = a.render.partition("?")
        # 25.12.: stdout carries the page and nothing else. What a module prints while it builds goes to stderr with the
        # prefix build_in_child passes on to the log; before, it stood above <!doctype html> in the page itself.
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said):
                code, raw = build(p, dict(parse_qsl(q)))
        finally:
            for ln in said.getvalue().splitlines()[-20:]:
                print(f"ui-tijek: {p}: {ln[:300]}", file=sys.stderr, flush=True)
        if code != 200:
            sys.exit(1)
        sys.stdout.buffer.write(raw)
        sys.stdout.flush()
        return
    if a.host not in ("127.0.0.1", "localhost", "::1") and not AUTH:
        sys.exit("Slušaš na javnoj adresi bez lozinke. Postavi UI_PASSWORD=... ili koristi SSH tunel (vidi --help).")
    srv = _bind(a.host, a.port)
    srv.verbose = a.verbose
    if os.environ.get("LEAGUE_AUTO_SELL", "1") == "1":  # competition auto sell; this process is league.db's only writer
        import threading
        from league import auto
        from ui.paper import market
        threading.Thread(target=auto.loop, args=(market,), daemon=True, name="auto-sell").start()
        # 10.11. (Jure: TP +40 % dotaknut, a prodaja se nije dogodila): the Autopilot's TP/SL every second, apart
        # from the 20-s pass over every player's positions
        # 27.11. (vlasnik: "Autopilot ... uklanja se potpuno", ops/autopilot_off): with it removed the same thread runs
        # at the learning cadence (demo exits every 30 s, 15 s only while an open real position is left)
        threading.Thread(target=auto.fast_loop, args=(market,), daemon=True, name="autopilot-izlazi").start()
        for name, target, kw in background_threads():
            threading.Thread(target=target, kwargs=kw, daemon=True, name=name).start()
    # 20.11. (2): the memory sampler names the page (and the stacks) while the memory is rising, not after
    import threading as _th
    from ops import mem as _mem
    _th.Thread(target=_mem.sampler_loop, daemon=True, name="ui-memorija").start()
    # heaviest pages rendered in the background right away and every 5 min, so a visit never waits for them
    from ui import landing
    landing.start()   # live numbers of the public page, counted in the background
    from ui import obavijesti
    obavijesti.start()   # 22.12.: notices for the owner (requests, waiting list, registrations) from their queue
    try:
        from ui import marketpub
        marketpub.warm()   # public market pages: numbers ready before the first visitor
    except Exception as e:  # noqa: BLE001
        print(f"marketpub: {e}", flush=True)
    from ui import coins
    coins.start()     # public top-100 Solana meme coins (Jupiter list every 3 h) -> public.db
    from ui import seoindex
    seoindex.start()  # 23.11. (SEO): the indexed core (sitemap, noindex) recomputed every 6 h -> public.db seo_core
    try:
        from analytics import gsc
        gsc.start()   # Google Search Console every 6 h -> analytics.db (only with GSC_SERVICE_ACCOUNT_JSON)
        from analytics import ga4
        ga4.start()   # GA4 Data API, same key, only with GA4_PROPERTY_ID
    except Exception as e:  # noqa: BLE001
        print(f"gsc: {e}", flush=True)
    pagecache.views(MAIN_VIEWS)
    pagecache.warm(list(WARM), warm_build, every_s=int(os.environ.get("UI_WARM_EVERY_S", "300")),
                   skip_fresh_s=WARM_SKIP_FRESH_S, idle_s=WARM_IDLE_S, data_changed=data_changed,
                   zastarjela=stari_izbornik)   # 9.11. (audit): the skip lives in warm(), so a kept page keeps its age
    pagecache.snapshot(SNAPSHOT_ONLY)   # 9.11.: /ekipe and /kol keep their last good build on disk (served while rebuilt)
    if os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("I18N_OFF"):
        import threading
        # English version: every known text of the app is translated in the background a few minutes after start
        # (after the maintenance run); already translated ones are skipped, so after the first time this is a no-op
        threading.Timer(float(os.environ.get("I18N_SEED_DELAY_S", "240")), i18n.seed).start()
    print(f"crypto-bot UI sluša na {a.host}:{a.port}" + ("  (sve adrese, lozinka uključena)" if a.host == "0.0.0.0" else "")
          + "  (Ctrl+C za kraj)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
