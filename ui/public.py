"""Public, indexable pages (no login): influencer leaderboard and one page per influencer, English (main) + Croatian.

- /influencers, /influencer/<handle>            English (x-default)
- /hr/influenceri, /hr/influencer/<handle>      Croatian
- /robots.txt, /sitemap.xml
Public = history and scores: calls older than PUBLIC_DELAY_S with their outcome. Fresh calls, live signals, wallets,
copy trading and everything else stay behind the login (and are sent with X-Robots-Tag: noindex by run_ui).
Pages are cached for CACHE_S, so search-engine crawlers cost almost nothing.
"""
import contextlib
import gzip
import importlib
import json
import math
import os
import re
import sqlite3
import threading
import time
from urllib.parse import quote

from ui.html import TABLE_CSS, TABLE_JS, esc, logo
from ui.urls import app_link as _app_link
from ui import favicon as _fav  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC_DELAY_S = 86400          # calls younger than this are members-only
CACHE_S = int(os.environ.get("PUBLIC_CACHE_S", "900"))
MIN_MEASURED = 3                # page exists
SITEMAP_MEASURED = 5            # page is offered to search engines
HANDLE = re.compile(r"[A-Za-z0-9_]{1,30}")
BAD = re.compile(r"nigg|fag|hitler|retard|nazi|rape|porn|fuck|cunt|dick|cock|pussy|dojk", re.I)

_cache, _lock = {}, threading.Lock()
_inflight = {}   # path -> Event while one thread builds that public page (23.11.)

L = {
    "en": dict(
        lb_title="Crypto influencer leaderboard: who really moves Solana tokens",
        lb_desc="{n} crypto influencers on X, ordered by the measured result of their calls: the first call of each "
                "Solana token, a day later, after cost, with the number of measured calls. Updated daily.",
        lb_h1="Crypto influencer leaderboard",
        lb_lead="We measure what the price did a day after the first call of every Solana token an influencer posts on "
                "X. The table is ordered by that measured result, after cost, with the number of measured calls next to it.",
        # 8.12. (revizija, prijedlog 9): result, measured calls, the share in plus with its range, the verdict word
        cols=("#", "Influencer", "Result", "Measured calls", "Up a day later", "Verdict"),
        lb_meas="measured",
        how_h="How to read the table",
        how=("Result: the average of the account's calls a day after the post, after cost, as if you had bought on "
             "every call and sold a day later. Only the first call of each token counts.",
             "Measured calls: first calls of the last {d} days with a clean measurement a day later (the outcome is "
             "measured, the call did not come after the price had already run up strongly, and we did not find it only "
             "by searching for tokens that had already risen).",
             "Up a day later: the share of those calls that were higher a day later after cost. The range under it "
             "shows how much of that share can be luck: the fewer the calls, the wider the range.",
             "Verdict: paid to follow (the result is positive, also without the best token), one token carries the "
             "plus (positive only because of one token), not worth following (the result is negative).",
             "Accounts with too few measured calls are listed under the table without numbers.",
             "Bots that post every new token are excluded. Calls younger than 24 hours are not shown.",
             "Past calls are not a prediction or financial advice."),
        p_title="@{h} crypto: calls, track record and score {sc} ({hit} hit rate) | MemeSonar",
        p_desc="How did @{h}'s Solana token calls play out? {m} calls measured: {hit} gained 50%+ within 24h, median "
               "peak {mx}, {rug} rugged. Updated daily.",
        summary="@{h} has posted {m} measured Solana token calls. {hit} of them gained at least 50% within 24 hours, "
                "the typical peak was {mx} and {rug} of the tokens rugged (fell 90%+). {late} of the calls came after "
                "the price had already doubled.",
        cards=("Score", "Hit rate", "Median 24h peak", "Rugs", "Followers", "Calls measured"),
        inf_h="Does the market listen?", inf=("Volume at least doubled in the hour after the post",
                                              "Price higher 1 hour after the post", "Typical views per post"),
        calls_h="Recent calls", calls_note="The first call on each token, older than 24 hours, with its measured outcome. Fresh calls are "
                                         "for members.",
        ccols=("Date", "Token", "Market cap", "1 h", "24 h", "24h peak", "Post"),
        ccols7=("Date", "Token", "Market cap", "1 h", "24 h", "7 d", "24h peak", "Post"),   # 21.12. (svjedodzba)
        locked="{n} new calls in the last 24 hours. Fresh calls are part of the Pro plan, which opens soon.",
        lb_lock="Calls younger than 24 hours, copyability and the accuracy of every score are part of the Pro plan, "
                "which opens soon.",
        cta="Request access", back="← All influencers", similar="Similar influencers", none="No measured calls yet.",
        post="post", foot="Not financial advice. Scores are measurements of past calls, not accusations or "
        "endorsements.", home="/", lb="/influencers", prof="/influencer/", login="Log in"),
    "hr": dict(
        lb_title="Ljestvica kripto influencera: tko stvarno pomiče Solana tokene",
        lb_desc="{n} crypto influencera na X-u, poredano po izmjerenom rezultatu poziva: prvi poziv svakog Solana "
                "tokena, dan kasnije, nakon troška, uz broj izmjerenih poziva. Osvježava se svaki dan.",
        lb_h1="Ljestvica crypto influencera",
        lb_lead="Mjerimo što je cijena napravila dan nakon prvog poziva svakog Solana tokena koji influencer objavi na "
                "X-u. Tablica je poredana po tom izmjerenom rezultatu, nakon troška, a uz njega stoji broj izmjerenih poziva.",
        cols=("#", "Influencer", "Rezultat", "Izmjereno poziva", "U plusu dan kasnije", "Presuda"),
        lb_meas="izmjereno",
        how_h="Kako čitati tablicu",
        how=("Rezultat: prosjek poziva računa dan nakon objave, nakon troška, kao da si kupio na svaki poziv i prodao "
             "dan kasnije. Broji se samo prvi poziv svakog tokena.",
             "Izmjereno poziva: prvi pozivi zadnjih {d} dana s čistim mjerenjem dan kasnije (ishod je izmjeren, poziv "
             "nije došao nakon što je cijena već snažno narasla i nismo ga našli tek pretragom tokena koji su već "
             "narasli).",
             "U plusu dan kasnije: udio tih poziva koji su dan kasnije bili viši nakon troška. Raspon ispod pokazuje "
             "koliko taj udio može biti slučajan: što je manje poziva, raspon je širi.",
             "Presuda: isplatilo se pratiti (rezultat je pozitivan i bez najboljeg tokena), plus nosi jedan token "
             "(pozitivan je samo zbog jednog tokena), ne isplati se pratiti (rezultat je negativan).",
             "Računi s premalo izmjerenih poziva navedeni su ispod tablice, bez brojki.",
             "Botovi koji objavljuju svaki novi token su izbačeni. Pozivi mlađi od 24 sata se ne prikazuju.",
             "Prošli pozivi nisu predviđanje ni financijski savjet."),
        p_title="@{h} kripto: pozivi, rezultati i ocjena {sc} (pogodak {hit}) | MemeSonar",
        p_desc="Kako su prošli pozivi Solana tokena od @{h}? Izmjereno {m} poziva: {hit} je naraslo 50%+ u 24 h, medijan "
               "vrha {mx}, {rug} rugova. Osvježava se svaki dan.",
        summary="@{h} je objavio {m} izmjerenih poziva Solana tokena. {hit} ih je naraslo barem 50% u 24 sata, tipičan "
                "vrh bio je {mx}, a {rug} tokena završilo je kao rug (pad 90%+). {late} poziva došlo je nakon što se "
                "cijena već udvostručila.",
        cards=("Ocjena", "Pogodak", "Medijan vrha 24 h", "Rugovi", "Pratitelji", "Izmjerenih poziva"),
        inf_h="Sluša li ga tržište?", inf=("Volumen se barem udvostručio u satu nakon objave",
                                           "Cijena viša sat nakon objave", "Tipičan broj pregleda objave"),
        calls_h="Zadnji pozivi", calls_note="Prvi poziv svakog tokena, stariji od 24 sata, s izmjerenim ishodom. Svježi pozivi su za "
                                         "članove.",
        ccols=("Datum", "Token", "Tržišna vrijednost", "1 h", "24 h", "Vrh 24 h", "Objava"),
        ccols7=("Datum", "Token", "Tržišna vrijednost", "1 h", "24 h", "7 d", "Vrh 24 h", "Objava"),
        locked="{n} novih poziva u zadnja 24 sata. Svježi pozivi dio su paketa Pro, koji se uskoro otvara.",
        lb_lock="Pozivi mlađi od 24 sata, kopirljivost i točnost svake ocjene dio su paketa Pro, koji se uskoro "
                "otvara.",
        cta="Zatraži pristup", back="← Svi influenceri", similar="Slični influenceri", none="Još nema izmjerenih poziva.",
        post="objava", foot="Nije financijski savjet. Ocjene su mjerenja prošlih poziva, a ne optužbe ili preporuke.",
        home="/hr", lb="/hr/influenceri", prof="/hr/influencer/", login="Prijava"),
}

# 9.11. (SEO plan 7.11.): the profile answers the navigational query "who is @handle" with tradable outcomes
# (ui/kolstats.py), a month-by-month history, best/worst call, the median account as the yardstick, and a FAQ.
P2 = {
    "en": dict(
        title="@{h} on X: crypto calls, track record, hit rate and rugs | MemeSonar",   # 13.11.: ≤ 60 chars w/o brand
        desc="Who is @{h} on X? {n} measured Solana token calls: price higher after 1 h in {up}, {hit} reached +15 %, "
             "median 24 h result {med}, {rug} rugged. Updated daily.",
        desc_few="Who is @{h} on X? We track their Solana token calls; {n} measured so far, too few for a verdict. "
                 "Updated daily.",
        who="<b>x.com/{h}</b>{name} · {f} followers · calls measured since {since}",
        h_h="What their calls did (clean, measured calls)",
        h_note="Clean = the first post on each token, outcome measured, not after the price had already doubled, not "
               "found through winner searches, older than 24 h. Bot accounts are excluded.",
        hcards=("Clean calls", "Higher after 1 h", "Reached +15 % in 24 h", "Median 24 h result", "Rugged (−90 %+)"),
        base_h="Against the median account", base="Median of {a} accounts with enough clean calls: higher after 1 h "
               "{up}, reached +15 % {hit}, median 24 h result {med}.",
        months_h="Month by month", mcols=("Month", "Calls", "Reached +15 %", "Median 24 h", "Rugs"),
        best_h="Best and worst call (24 h result)", best="Best", worst="Worst",
        sess_h="When they post", sess={"asia": "Asia (00–08 UTC)", "eu": "Europe (08–14 UTC)", "us": "US (14–24 UTC)"},
        few="Too little data", few_note="Too few clean measured calls for a verdict yet. The page stays out of "
            "search results until there is enough data.",
        lock="{n} new calls in the last 24 hours. Fresh calls, the copyability of this account and the measured "
             "accuracy of its verdict are part of the Pro plan, which opens soon.",
        faq=(("Is @{h} a good crypto caller?", "{verdict}"),
             ("How many of @{h}'s calls reached +15 %?", "{hit} of {n} clean measured calls reached +15 % within 24 "
              "hours; the median account in our data reaches it {bhit} of the time."),
             ("Does @{h} call rugs?", "{rug} of the tokens @{h} called fell 90 % or more within 24 hours ({rugn} of "
              "{n} measured calls).")),
        tg_same="The same brand on Telegram: {c}"),
    "hr": dict(
        title="@{h} na X-u: kripto pozivi, rezultati, pogodak i rugovi | MemeSonar",
        desc="Tko je @{h} na X-u? {n} izmjerenih poziva Solana tokena: cijena viša nakon 1 h u {up}, {hit} doseglo "
             "+15 %, medijan nakon 24 h {med}, {rug} rugova. Osvježava se svaki dan.",
        desc_few="Tko je @{h} na X-u? Pratimo njegove pozive Solana tokena; dosad {n} izmjerenih, premalo za presudu. "
                 "Osvježava se svaki dan.",
        who="<b>x.com/{h}</b>{name} · {f} pratitelja · pozive mjerimo od {since}",
        h_h="Što su mu pozivi napravili (čisti, izmjereni pozivi)",
        h_note="Čisti = prva objava o svakom tokenu, ishod izmjeren, ne nakon što se cijena već udvostručila, ne "
               "nađeni preko pretrage pobjednika, stariji od 24 h. Bot računi su izbačeni.",
        hcards=("Čistih poziva", "Viša nakon 1 h", "Doseglo +15 % u 24 h", "Medijan nakon 24 h", "Rug (−90 %+)"),
        base_h="U odnosu na medijan računa", base="Medijan {a} računa s dovoljno čistih poziva: viša nakon 1 h {up}, "
               "doseglo +15 % {hit}, medijan nakon 24 h {med}.",
        months_h="Mjesec po mjesec", mcols=("Mjesec", "Pozivi", "Doseglo +15 %", "Medijan 24 h", "Rugovi"),
        best_h="Najbolji i najgori poziv (rezultat nakon 24 h)", best="Najbolji", worst="Najgori",
        sess_h="Kad objavljuje", sess={"asia": "Azija (00–08 UTC)", "eu": "Europa (08–14 UTC)", "us": "SAD (14–24 UTC)"},
        few="Premalo podataka", few_note="Premalo čistih izmjerenih poziva za presudu. Stranica ostaje izvan "
            "rezultata pretrage dok ne skupi dovoljno podataka.",
        lock="{n} novih poziva u zadnja 24 sata. Svježi pozivi, kopirljivost ovog računa i izmjerena točnost njegove "
             "presude dio su paketa Pro, koji se uskoro otvara.",
        faq=(("Je li @{h} dobar kripto caller?", "{verdict}"),
             ("Koliko je poziva od @{h} doseglo +15 %?", "{hit} od {n} čistih izmjerenih poziva doseglo je +15 % unutar "
              "24 sata; medijan računa u našim podacima dosegne ga u {bhit} slučajeva."),
             ("Zove li @{h} rugove?", "{rug} tokena koje je @{h} pozvao palo je 90 % ili više unutar 24 sata ({rugn} od "
              "{n} izmjerenih poziva).")),
        tg_same="Isti brend na Telegramu: {c}"),
}

EXTRA_CSS = """
.ph1{padding:56px 0 8px}.ph1 h1{font-size:clamp(32px,5.5vw,52px);margin:10px 0 14px;text-align:left;max-width:none}
.ph1 .lead{margin-bottom:24px}.crumb{color:var(--mut);font-size:14px}.crumb a{color:var(--acc)}
.tw{overflow-x:auto;border:1px solid var(--line);border-radius:18px;background:#fff;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;width:100%;font-size:15px}th,td{padding:12px 14px;text-align:left;white-space:nowrap;
border-bottom:1px solid var(--line)}th{font-size:13px;color:var(--mut);font-weight:600;background:var(--soft)}
tr:last-child td{border-bottom:0}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}td a{color:var(--acc);font-weight:600}
@media(max-width:700px){.tw th,.tw td{padding:9px 10px}}
.pos{color:var(--good-t,#15803d)}.neg{color:#dc2626}.mut{color:var(--mut)}
.cards{display:grid;grid-template-columns:repeat(6,1fr);gap:12px;margin:8px 0 28px}
@media(max-width:900px){.cards{grid-template-columns:repeat(3,1fr)}}@media(max-width:520px){.cards{grid-template-columns:1fr 1fr}}
.card{border:1px solid var(--line);border-radius:18px;padding:16px;background:#fff}.card b{display:block;font-size:26px;
letter-spacing:-.02em;font-weight:760}.card span{color:var(--mut);font-size:13px}
.lock{display:flex;gap:16px;align-items:center;justify-content:space-between;flex-wrap:wrap;background:var(--fg);color:#fff;
border-radius:18px;padding:20px 22px;margin:18px 0}.lock p{margin:0;color:#cbd2df}.lock .btn{background:#fff;color:var(--fg)}
h2.s{font-size:24px;margin:40px 0 12px}ul.how{color:var(--mut);padding-left:20px}ul.how li{margin:6px 0}ul.how a{color:var(--acc)}
.charts{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:0 0 18px}@media(max-width:760px){.charts{grid-template-columns:1fr}}
ul.lk{list-style:none;padding:0;margin:12px 0 16px;display:grid;gap:8px;color:#cbd2df}
.cards .card{min-width:0}.cards .card b{overflow-wrap:anywhere}@media(max-width:600px){.cards .card b{font-size:19px}}
.m{display:none;font-size:12px}@media(max-width:600px){table.coins .x{display:none}table.coins .m{display:block}table.coins td,table.coins th{white-space:normal;padding:10px 8px}table.coins td.n{white-space:nowrap}table.coins{font-size:14px}table.coins td{overflow-wrap:anywhere}}
.gl{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}@media(max-width:900px){.gl{grid-template-columns:1fr 1fr}}@media(max-width:560px){.gl{grid-template-columns:1fr}}
.gi{border:1px solid var(--line);border-radius:16px;padding:16px;background:#fff;display:block}.gi:hover{border-color:#cfd5e1}.gi b{display:block;color:var(--acc)}.gi span{color:var(--mut);font-size:14px;line-height:1.45;display:block;margin-top:4px}
.fl{margin:0 0 10px}.fl a{color:var(--fg);font-weight:500}
.gbody{max-width:720px;font-size:17.5px}.gbody p{margin:0 0 14px}
.cbr{display:grid;grid-template-columns:130px 1fr 70px;gap:10px;align-items:center;font-size:14px;margin:4px 0}.cbr i{height:10px;background:var(--soft);border-radius:8px;overflow:hidden;display:block}.cbr em{display:block;height:100%;border-radius:8px}.cbr b{text-align:right;white-space:nowrap}.lbt{margin:0 0 12px}
.rng{display:flex;justify-content:space-between;font-size:13px;color:var(--mut);margin-top:4px}
.vdc{white-space:nowrap}.vd{display:inline-block;width:8px;height:8px;border-radius:50%;background:#cfd5e1;margin:0 6px 1px 0;vertical-align:middle}
.vd.good{background:#16a34a}.vd.warn{background:#d97706}.vd.bad{background:#dc2626}
.cards.c5{grid-template-columns:repeat(5,1fr)}@media(max-width:900px){.cards.c5{grid-template-columns:repeat(3,1fr)}}
@media(max-width:520px){.cards.c5{grid-template-columns:1fr 1fr}}
.chips{display:flex;flex-wrap:wrap;gap:8px}.chips a{border:1px solid var(--line);border-radius:999px;padding:6px 14px;
font-size:14px;background:#fff}
"""


def _kol_db():
    return os.environ.get("KOL_DB") or os.path.join(ROOT, "kol.db")


def _con():
    p = _kol_db()
    if not os.path.exists(p) or not os.path.getsize(p):
        return None
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def _pct(x, signed=False):
    if x is None:
        return "–"
    return f"{x * 100:+.0f}%" if signed else f"{x * 100:.0f}%"


def _int(x, lang):
    if x is None:
        return "–"
    s = f"{x:,.0f}"
    return s.replace(",", ".") if lang == "hr" else s


def _loc(s, lang):
    """13.11. (SEO audit: English number formats on Croatian pages, "$465.2M i 563.022 holdera"): decimal comma and
    thousands point on the Croatian pages, as ui/coinseo already does."""
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".") if lang == "hr" else s


def _usd(x, lang="en"):
    if not x:
        return "–"
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if x >= div:
            return _loc(f"${x / div:.1f}{suf}", lang)
    return _loc(f"${x:.0f}", lang)


def _cls(x):
    return "" if x is None else ("pos" if x > 0 else "neg" if x < 0 else "")


def _sym(sym, token):
    s = (sym or "").strip() or (token or "")[:4] + "…"
    return s[0] + "***" if BAD.search(s) else s[:18]


STAR_FOLLOWERS = 100_000


def star_handles():
    """Famous influencers we follow on purpose ('Stars', kol/collect.stars), lowercased."""
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kol", "config.json")) as f:
            cfg = json.load(f)
        from kol.collect import stars_cfg
        return {h.lower() for h in stars_cfg(cfg)["handles"]} | list_star_handles()
    except Exception:  # noqa: BLE001
        return list_star_handles()


def list_star_handles():
    """Stars from public influencer lists (kol/stars_list.json): candidates until they pass the trial."""
    try:
        from kol import discover
        return {h.lower() for h in discover.list_stars()}
    except Exception:  # noqa: BLE001
        return set()


def is_star(r, stars=None):
    stars = star_handles() if stars is None else stars
    return (r.get("followers") or 0) >= STAR_FOLLOWERS or r["handle"].lower() in stars


INFL_TTL_S = 300   # 23.11. (hitno): one shared copy of the rows per process (ui/javniteret.shared)


def influencers():
    """Public rows: measured X influencers, no bots, best score first. Stars need one measured call, others three.
    23.11. (hitno): every /influencer/<h> and /macro-influencer/<h> page read the whole kols table with its stats
    JSON (150-200 MB per page in a burst of a dozen); now one thread reads it and the copy is shared INFL_TTL_S.
    The rows are shared: callers must not change them."""
    from ui import javniteret
    p = _kol_db()
    return javniteret.shared(("influencers", p), INFL_TTL_S, _influencers, version=javniteret.file_version(p))


def _influencers():
    con = _con()
    if con is None:
        return []
    try:
        try:
            rows = con.execute("SELECT handle, name, followers, score, stats, COALESCE(bot, 0) bot FROM kols "
                               "WHERE score IS NOT NULL ORDER BY score DESC").fetchall()
        except sqlite3.OperationalError:
            rows = con.execute("SELECT handle, name, followers, score, stats, 0 bot FROM kols "
                               "WHERE score IS NOT NULL ORDER BY score DESC").fetchall()
    finally:
        con.close()
    out = []
    stars, listed = star_handles(), list_star_handles()
    for r in rows:
        h = r["handle"]
        if r["bot"] or not HANDLE.fullmatch(h or "") or BAD.search(h):
            continue
        s = json.loads(r["stats"] or "{}")
        if h.lower() in listed and s.get("trial"):  # from a public list: shown only once it has passed the trial
            continue
        star = (r["followers"] or 0) >= STAR_FOLLOWERS or h.lower() in stars
        if s.get("measured", 0) < (1 if star else MIN_MEASURED):
            continue
        out.append({"handle": h, "name": r["name"], "followers": r["followers"], "score": r["score"], "s": s})
    return out


SECNAV_L = {"en": ("Page sections", "Back to top"), "hr": ("Sekcije stranice", "Povratak na vrh")}


def _ga_tag(lang):
    from analytics import ga4
    from ui import deploypage
    return ga4.tag(lang) + deploypage.register_tag()   # + friendly deploy page instead of Render's 502


# Share cards (scripts/og_cards.py): the section a public path belongs to -> ui/static/landing/og-<key>[-hr].jpg
OG_PREFIX = (("kols", ("/influencer", "/macro-influencer")),   # 15.11.: the macro influencers share the influencer card
             ("coins", ("/solana-meme-coins", "/coin/", "/how-to-buy", "/rug-check", "/solana-", "/meme-coin", "/best-time")),
             ("tools", ("/best-crypto-tools",)),
             ("learn", ("/blog", "/glossary")))
OG_ALT = {"home": ("MemeSonar: measured data on Solana memecoins, after real costs",   # 28.11.
                   "MemeSonar: izmjereni podaci o Solana memecoinima, nakon stvarnog troška"),
          "kols": ("Crypto influencer leaderboard on MemeSonar", "Ljestvica kripto influencera na MemeSonaru"),
          "coins": ("Top 100 Solana meme coins, live, on MemeSonar", "Top 100 Solana meme coina uživo na MemeSonaru"),
          "tools": ("Best crypto tools compared on MemeSonar", "Usporedba kripto alata na MemeSonaru"),
          "learn": ("Crypto guides and glossary on MemeSonar", "Kripto vodiči i rječnik na MemeSonaru")}


def og_card(path_en, lang="en"):
    """(image path, alt text) of the share card for a public page, by the English path of the page."""
    key = next((k for k, pre in OG_PREFIX if any(path_en.startswith(x) for x in pre)), "home")
    # 1.12.: the home card was redrawn for the new front page; ?v= makes X/Facebook fetch it again instead of their
    # cached old picture
    ver = "?v=2" if key == "home" else ""
    return f"/static/landing/og-{key}{'-hr' if lang == 'hr' else ''}.jpg{ver}", OG_ALT[key][lang == "hr"]


def og_tags(lang, image_url, alt, w=1200, h=630):
    """Image part of the share preview (WhatsApp, Facebook, X, Slack...): size and alt let them show it large right away."""
    return (f'<meta property="og:image" content="{image_url}"><meta property="og:image:width" content="{w}">'
            f'<meta property="og:image:height" content="{h}"><meta property="og:image:alt" content="{esc(alt)}">'
            f'<meta property="og:site_name" content="MemeSonar"><meta property="og:locale" content="{"hr_HR" if lang == "hr" else "en_US"}">'
            f'<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="{image_url}">')


# 13.11. (Jure: "provjeri još jednom SEO metatitlove"): Google shows ~60 characters of a title (and the site name
# on its own line above the result) and ~160 of a description; longer ones were cut mid-word on 61 of 70 audited pages
# (ops/seoaudit.py). seo_title/seo_desc trim every public page in one place instead of 300 hand-written strings.
TITLE_SOFT, TITLE_MAX, DESC_MAX = 60, 70, 160
_BRAND = re.compile(r"\s+[|·]\s+MemeSonar\s*$")


def seo_title(title):
    """The <title>: over TITLE_SOFT the " | MemeSonar" tail goes (Google names the site anyway), over TITLE_MAX also
    a closing "(...)" aside; whatever is left is kept whole (never cut mid-phrase)."""
    t = " ".join((title or "").split())
    if len(t) > TITLE_SOFT:
        t = _BRAND.sub("", t)
    if len(t) > TITLE_MAX:
        t = re.sub(r"\s*\([^()]*\)\s*$", "", t) or t
    return t


def seo_desc(desc):
    """The meta description in at most DESC_MAX characters: whole sentences when they leave 115+ characters, else cut
    at a word with an ellipsis."""
    d = " ".join((desc or "").split())
    if len(d) <= DESC_MAX:
        return d
    cut = d[:DESC_MAX + 1]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    if end >= 115:
        return d[:end + 1]
    cut = d[:DESC_MAX]
    return cut[:cut.rfind(" ")].rstrip(" ,;:–-(") + "…"


NOT_FOUND = {"en": ("Page not found · MemeSonar", "This page does not exist or has moved.", "Home"),
             "hr": ("Stranica nije pronađena · MemeSonar", "Ova stranica ne postoji ili je premještena.", "Naslovnica")}


def not_found_html(path):
    """The 404 page of the public site. 13.11.: it used to declare canonical + hreflang of /influencers, so Google
    could fold every broken URL into the leaderboard; now no canonical, no alternates, noindex, the visitor's own
    language and links to every section."""
    lang = "hr" if path == "/hr" or path.startswith("/hr/") else "en"
    title, lead, home = NOT_FOUND[lang]
    links = " · ".join(f"<a href={p}>{esc(lab)}</a>" for p, lab, *_ in SECTIONS[lang])
    body = (f"<section class=ph1><h1>404</h1><p class=lead>{esc(lead)}</p>"
            f"<p><a href={L[lang]['home']}>{esc(home)}</a> · {links}</p></section>")
    return _shell(lang, title, lead, "/", "/hr", body, not_found=True)


def _shell(lang, title, desc, path_en, path_hr, body, canonical_lang=None, jsonld="", og_image=None,
           og_type="website", noindex=False, not_found=False):
    """Page frame. path_hr=None: English-only page (no Croatian alternate; the language switch goes to /hr).
    noindex: the page exists (links keep working) but is not offered to search engines (too little data).
    not_found: the 404 page: noindex, no canonical, no hreflang (it is no copy of any other page)."""
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    title, desc = seo_title(title), seo_desc(desc)
    card, og_alt = og_card(path_en, lang)
    og_alt = title if og_image else og_alt     # a page with its own cover (blog post): the alt is its title
    og_image = og_image or card
    t = L[lang]
    from ui.landing import CSS
    svg, name = logo(30)
    from ui import blog, blogviz, botguides, calcs, secnav, tools
    canon = base + (path_en if lang == "en" or not path_hr else path_hr)
    switch = (f"<a class=lnk href={path_hr or '/hr'} hreflang=hr>HR</a>" if lang == "en" else
              f"<a class=lnk href={path_en} hreflang=en>EN</a>")
    alt = (f'<link rel=alternate hreflang=en href="{base}{path_en}"><link rel=alternate hreflang=hr href="{base}{path_hr}">'
           f'\n<link rel=alternate hreflang=x-default href="{base}{path_en}">') if path_hr and not not_found else ""
    head_canon = "" if not_found else f'<link rel=canonical href="{canon}">'
    return f"""<!doctype html><html lang={lang}><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover"><title>{esc(title)}</title>
<meta name=description content="{esc(desc)}">{head_canon}
{'<meta name=robots content="noindex,follow">' if noindex or not_found else ''}{alt}
<meta property="og:type" content="{og_type}"><meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">{'' if not_found else f'<meta property="og:url" content="{canon}">'}
{og_tags(lang, base + og_image, og_alt)}<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name=theme-color content="#ffffff">{_fav.HEAD}{jsonld}
<style>{CSS}{EXTRA_CSS}{_nav_css()}{blog.CSS}{blogviz.CSS}{tools.CSS}{botguides.CSS}{calcs.CSS}{secnav.CSS}{TABLE_CSS}</style></head><body>
<nav class='top s'><div class=w><a class=brand href={t['home']}>{svg}<span>{esc(name)}</span></a><span class=sp></span>
{nav_links(lang)}{switch}
<a class=lnk href={_app_link('/prijava')}>{t['login']}</a><a class='btn p sm' href={'/pricing' if lang == 'en' else '/hr/cijene'}>{'Pricing' if lang == 'en' else 'Cijene'}</a>{mobile_menu(lang)}</div></nav>
<main class=w>{secnav.markup(*SECNAV_L[lang], lang=lang)}{body}</main>
<footer style='margin-top:64px'><div class=w>{_foot_links(lang)}{_foot_extra(lang)}© {time.gmtime().tm_year} {esc(name)} · {t['foot']}</div></footer>
<script>{secnav.JS}{TABLE_JS}</script>{_ga_tag(lang)}</body></html>"""


# 25.12. (pregled dizajna, vlasnik odobrio): the groups are named by size, not "rising stars" "worth finding early": the
# page's own chart says their typical call lost more in a day than the big names'. rising_minus is said only while the
# measured calls of the group say so (_mostly_minus)
LB_T = {
    "en": dict(rising="Smaller accounts", stars="Big accounts",
               rising_note="Lesser-known accounts.", rising_minus="Most of their calls are down a day later too.",
               stars_note="The most famous crypto influencers ({f}+ followers or on our list: Murad, Ansem and co.). "
                          "Measured the same way.",
               stars_wait="Also followed: {h}. Their numbers appear here after their first measured calls.",
               why_h="Why the biggest names are harder to profit from",
               why=("Masses follow them, and so do bots. The moment a star posts a token, sniper bots buy in the same second.",
                    "On Solana, when many buys hit at once, the network puts the ones paying a higher <a href=/glossary/priority-fee>priority fee</a> "
                    "(or Jito tip) first. Bots pay more than you, so they always get the lowest price.",
                    "Your buy lands after theirs and pushes the price up; the bots sell to you within minutes. This is "
                    "<a href=/glossary/front-running>front-running</a>.",
                    "<a href=/blog/why-big-influencer-calls-are-hard-to-trade>Read the full explanation, with a bot-queue calculator →</a>"),
               cmp_h="What happened after their calls (median)", cmp=("24 hours after", "1 hour after", "Calls measured"),
               collect_h="Too few measured calls",
               collect_note="Too few measured calls in the last {d} days to say anything. Their profiles show what we "
                            "have measured so far.",
               none_enough="In the last {d} days no account has enough measured calls for a result yet."),
    "hr": dict(rising="Manji računi", stars="Veliki računi",
               rising_note="Manje poznati računi.", rising_minus="I kod njih je većina poziva dan kasnije u minusu.",
               stars_note="Najpoznatiji kripto influenceri ({f}+ pratitelja ili s našeg popisa: Murad, Ansem i ekipa). "
                          "Mjereni na isti način.",
               stars_wait="Pratimo i: {h}. Njihove brojke pojavit će se ovdje nakon prvih izmjerenih poziva.",
               why_h="Zašto je na najvećim imenima teže zaraditi",
               why=("Prati ih masa ljudi, a s njima i botovi. Čim zvijezda objavi token, snajperski botovi kupe u istoj sekundi.",
                    "Na Solani, kad puno kupnji stigne odjednom, mreža prvo obradi one s većom <a href=/hr/rjecnik/prioritetna-naknada>prioritetnom naknadom</a> "
                    "(ili Jito tipom). Botovi plate više od tebe, pa uvijek dobiju najnižu cijenu.",
                    "Tvoja kupnja dođe iza njihove i gura cijenu gore, a botovi ti prodaju u par minuta. To je "
                    "<a href=/hr/rjecnik/front-running>front-running</a>.",
                    "<a href=/hr/blog/zasto-je-tesko-trgovati-pozive-velikih-influencera>Cijelo objašnjenje s kalkulatorom reda botova →</a>"),
               cmp_h="Što se dogodilo nakon njihovih poziva (medijan)", cmp=("Dan nakon", "Sat nakon", "Izmjerenih poziva"),
               collect_h="Premalo izmjerenih poziva",
               collect_note="U zadnjih {d} dana imaju premalo izmjerenih poziva da išta kažemo. Na profilu je ono što "
                            "smo dosad izmjerili.",
               none_enough="U zadnjih {d} dana još nitko nema dovoljno izmjerenih poziva za rezultat."),
}


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def _call_stats(handles):
    """Median 24 h result and 1 h change of the clean calls of these influencers (ui/kolstats.CLEAN: first call per
    token, older than 24 h). 8.12. (audit influenceri-5): was the median 24 h PEAK of every post, repeats included."""
    if not handles:     # 10.11.: asked before opening, an empty list used to leave the connection open
        return None
    con = _con()
    if con is None:
        return None
    from ui import kolstats as KS
    try:
        q = ",".join("?" * len(handles))
        rows = con.execute(f"SELECT r24h, r1h FROM {KS.source(('c.r1h', 'c.r24h'))} WHERE {KS.CLEAN} AND handle IN ({q})",
                           (int(time.time()) - PUBLIC_DELAY_S, *handles)).fetchall()
    except sqlite3.OperationalError:
        return None
    finally:
        con.close()
    rows = [r for r in rows if r[0] is not None]
    if not rows:
        return None
    return _median([r[0] for r in rows]), _median([r[1] for r in rows]), len(rows)


BOARD_TTL_S = 900   # 8.12.: the clean numbers of every account, one pass over kol.db per 15 min, shared


def clean_board():
    """{lowercase handle: ui/kolstats.board row (n, up1h, hit15, med24, rug)}: the same clean calls as the profile,
    for the leaderboard and the profile's similar-accounts chips. {} without kol.db (the board then ranks nobody)."""
    from ui import javniteret
    return javniteret.shared(("clean_board", _kol_db()), BOARD_TTL_S, _clean_board)


def _clean_board():
    from ui import kolstats as KS
    con = _con()
    if con is None:
        return {}
    try:
        return {h.lower(): v for h, v in KS.board(con).items()}
    finally:
        con.close()


def is_ranked(b):
    """8.12. (audit influenceri-2): an account gets a rank (and its score is shown) only with at least
    kolstats.MIN_CLEAN clean calls, the number its profile needs before it says anything."""
    from ui import kolstats as KS
    return bool(b) and (b.get("n") or 0) >= KS.MIN_CLEAN


def _rng(s):
    """' (35–61)' after a public score: the same 80% range the private page shows (kol/validate.py), so 66 on four
    calls reads as four calls (audit 4.11. evening)."""
    lo, hi = s.get("score_lo"), s.get("score_hi")
    return f" <span class=mut>({lo:.0f}–{hi:.0f})</span>" if lo is not None and hi is not None else ""


def _verdicts():
    """{handle malim slovima: redak presude} iz ui/kolsummary.verdict_stats(14): ista presuda (1 h i 24 h) kao ljestvica
    u aplikaciji, profil i Autopilot (10.11., Jure, prijedlog 4.0 i 4.4). Brojke su zbirne (postotak), pa ne otkrivaju
    svježe pozive koji su samo za članove. {} kad se ne može izračunati: stranica radi i bez stupaca."""
    try:
        from kol import store
        from ui import kolsummary
        kdb = _kol_db()
        st = kolsummary.verdict_stats(14, kol_db=None if kdb == store.DB else kdb)
    except Exception as e:  # noqa: BLE001 - javna stranica mora raditi i bez minutne provjere
        print(f"public: presuda: {type(e).__name__}: {e}", flush=True)
        return {}
    return {k.lower(): v for k, v in st.items()}


def _verdict_cells(v, lang):
    """Tri ćelije: presuda (točka + riječ), 1 h, 24 h. Bez poziva u 14 dana: "premalo poziva" i crtice."""
    from ui import kolsummary as KS
    if not v:
        k, n = "premalo", 0
        h1 = d24 = None
    else:
        k, n = v["key"], v["n"]
        # 8.12. (audit influenceri-4): the 1 h share from fewer than VERDICT_MIN_N measured calls is not shown either
        # ("too few calls 100 %" was one or two calls), the same rule as the 24 h cell below
        h1 = v["h1"] if (v.get("n1") or 0) >= KS.VERDICT_MIN_N else None
        # 10.11. (pregled): like ui/kol.py, a 24-h share from fewer than VERDICT_MIN_N calls is not shown ("100 %" of 1)
        d24 = v["plus24"] / v["n24"] if (v.get("n24") or 0) >= KS.VERDICT_MIN_N else None
    word = KS.VERDICT_WORD_EN[k] if lang == "en" else (v["word"] if v else KS.VERDICT_WORD[k])
    if lang == "en" and v and v.get("few") == "mjerenja":   # 8.12. (audit influenceri-3): calls, but not measured
        word = KS.VERDICT_UNMEASURED_EN
    few = " mut" if k == "premalo" else ""
    return (f"<td class=vdc><span class='vd {KS.VERDICT_DOT[k]}'></span>{esc(word)}</td>"
            f"<td class='n vdc{few}'>{_pct(h1)}</td><td class='n vdc{few}'>{_pct(d24)}</td>")


def follow():
    """ui/kolprati.shared of the public kol.db: {"by", "board", "low", "total"} of the measured window, one read per 15
    min for every public page (leaderboard, profiles, API). Empty without kol.db."""
    from ui import kolprati
    return kolprati.shared(_kol_db())


def follow_of(handle, fol=None):
    """The measured summary (ui/kolprati.summary) of one public handle, whatever the case it is stored in; None when
    the account has no measured call in the window."""
    fol = follow() if fol is None else fol
    b = fol["board"]
    return b.get(handle) or b.get(fol["low"].get((handle or "").lower()) or "")


MINUS_MIN_N = 10   # calls a group needs before the page says what most of them did (as the chart of the two groups)


def _mostly_minus(sums):
    """True when under half of the measured calls of these accounts (follow_of summaries) were up a day later."""
    n = sum(s.get("n") or 0 for s in sums)
    return n >= MINUS_MIN_N and sum(s.get("plus") or 0 for s in sums) * 2 < n


def _lb_answer(lang, tot):
    """The leaderboard's first line: the home page's own influencer number (ui/naslovnica.kol_number: the same rows,
    cost and words), from the totals of the board below it; "" below the home page's minimum."""
    from ui import naslovnica as N
    if not tot or not tot.get("n") or tot["n"] < N.KOL_MIN_N:
        return ""
    t = N.T[lang]
    day = time.strftime("%Y-%m-%d", time.gmtime(tot["ts"]))
    return (f"<p class=lead id=lb-answer style='margin-bottom:8px'><b>{N.pct(tot['plus'] / tot['n'], lang)}</b> "
            f"{t['p_kol']}. <span class=mut style='display:block;font-size:14px;margin-top:2px'>"
            f"{t['p_kol_m'].format(n=N.num(tot['n'], lang), d=N.day_text(day, lang))}</span></p>")


def leaderboard(lang):
    """8.12. (revizija, prijedlog 9): ordered by the measured result of following the account's calls (ui/kolprati:
    the home page's computation per account), with the number of measured calls next to it; columns result, measured
    calls, share in plus with its range, verdict word. Accounts below the minimum sample are listed after the table,
    labelled "premalo izmjerenih poziva", without numbers."""
    from ui import kolprati as KP, naslovnica as N
    t, x = L[lang], LB_T[lang]
    kt = KP.TXT[lang]
    allrows = influencers()
    stars = star_handles()
    fol = follow()
    fs = {r["handle"]: follow_of(r["handle"], fol) or {} for r in allrows}
    by_h = {r["handle"]: r for r in allrows}
    allrows = [by_h[h] for h in KP.order(list(by_h), fs)]
    star_rows = [r for r in allrows if is_star(r, stars)][:50]
    rising = [r for r in allrows if not is_star(r, stars)][:100]
    c = t["cols"]
    cls = ("", "", "n", "n x", "n", "x vdc")
    head = "".join(f"<th class='{k}'>{h}</th>" for k, h in zip(cls, c))

    def table(rows):
        ranked = [r for r in rows if fs[r["handle"]].get("enough")]
        trs = []
        for i, r in enumerate(ranked, 1):
            s = fs[r["handle"]]
            word = esc(kt["word"][s["key"]])
            dot = f"<span class='vd {KP.DOT[s['key']]}'></span>"
            trs.append(
                f"<tr><td class=mut>{i}</td><td class=lbr><a href=\"{t['prof']}{r['handle']}\">@{esc(r['handle'])}</a>"
                f"<small class=m>{dot}{word} · {t['lb_meas']} {KP.fmt_int(s['n'], lang)}</small></td>"
                f"<td class='n {_cls(s['result'])}'><b>{KP.fmt_pct(s['result'], lang, True)}</b></td>"
                f"<td class='n x'>{KP.fmt_int(s['n'], lang)}</td>"
                f"<td class='n lbr'><span>{KP.fmt_pct(s['share'], lang)}"
                f"<small>{esc(kt['approx'].format(r=KP.fmt_range(s['lo'], s['hi'], lang)))}</small></span></td>"
                f"<td class='x vdc'><span>{dot}{word}</span></td></tr>")
        rest = [r for r in rows if not fs[r["handle"]].get("enough")]
        # review 9.12.: with only too-few accounts, "no measured calls yet" contradicted the list below it
        empty = x["none_enough"].format(d=N.KOL_DAYS) if rest else t["none"]
        out = (f"<div class=tw><table class=coins><thead><tr>{head}</tr></thead><tbody>{''.join(trs)}</tbody></table></div>"
               if trs else f"<p class=mut>{empty}</p>")
        if rest:
            out += (f"<h3 style='margin:22px 0 6px;font-size:17px'>{x['collect_h']}</h3>"
                    f"<p class=mut>{x['collect_note'].format(d=N.KOL_DAYS)}</p>"
                    "<div class=chips>" + "".join(f"<a href=\"{t['prof']}{r['handle']}\">@{esc(r['handle'])}</a>"
                                                  for r in rest) + "</div>")
        return out
    have = {r["handle"].lower() for r in star_rows}
    waiting = sorted(h for h in stars if h not in have)
    from kol.collect import STARS_DEFAULT
    nice = {h.lower(): h for h in STARS_DEFAULT}
    wait_txt = (f"<p class=mut style='font-size:14px'>{x['stars_wait'].format(h=', '.join('@' + esc(nice.get(h, h)) for h in waiting))}</p>"
                if waiting else "")
    # visual: the two groups after their calls
    cs, cr = _call_stats([r["handle"] for r in star_rows]), _call_stats([r["handle"] for r in rising])
    cmp = ""
    if cs and cr and cs[2] >= 10 and cr[2] >= 10:   # too few calls would make the comparison noise
        top = max(abs(cs[0] or 0), abs(cr[0] or 0), 0.01)
        def bar(label, v):   # 25.12.: red = down, green = up (was one colour per group, orange and purple for losses)
            w = max(2, min(100, abs(v or 0) / top * 100))
            col = "#94a3b8" if not round((v or 0) * 100) else "#dc2626" if v < 0 else "#16a34a"
            return (f"<div class=cbr><span>{label}</span><i><em style='width:{w:.0f}%;background:{col}'></em></i>"
                    f"<b style='font-size:16px'>{KP.fmt_pct(v, lang, True)}</b></div>")
        cmp = (f"<div class=card style='margin:18px 0;padding:20px'><b style='font-size:16px'>{x['cmp_h']}</b>"
               f"<p class=mut style='margin:10px 0 4px;font-size:13px'>{x['cmp'][0]}</p>"
               + bar(x["rising"], cr[0]) + bar(x["stars"], cs[0])
               + f"<p class=mut style='margin:12px 0 4px;font-size:13px'>{x['cmp'][1]}</p>"
               + bar(x["rising"], cr[1]) + bar(x["stars"], cs[1])
               + f"<p class=mut style='font-size:12.5px;margin:10px 0 0'>{x['cmp'][2]}: {x['rising']} {cr[2]} · "
                 f"{x['stars']} {cs[2]}</p></div>")
    why = "".join(f"<li>{w}</li>" for w in x["why"])
    note = x["rising_note"] + (" " + x["rising_minus"] if _mostly_minus([fs[r["handle"]] for r in rising]) else "")
    tabs = (f"<div class='btabs lbt'><button type=button data-t=rising class=on>{x['rising']} ({len(rising)})</button>"
            f"<button type=button data-t=stars>{x['stars']} ({len(star_rows)})</button></div>"
            f"<div class=bp data-p=rising><p class=mut>{note}</p>{table(rising)}</div>"
            f"<div class=bp data-p=stars hidden><p class=mut>{x['stars_note'].format(f=_int(STAR_FOLLOWERS, lang))}</p>"
            f"{table(star_rows)}{wait_txt}</div>")
    js = ("<script>document.querySelectorAll('.lbt button').forEach(t=>t.onclick=()=>{document.querySelectorAll('.lbt button')"
          ".forEach(b=>b.classList.toggle('on',b===t));document.querySelectorAll('.bp[data-p]').forEach(p=>p.hidden="
          "p.dataset.p!==t.dataset.t);history.replaceState(null,'','#'+t.dataset.t)});"
          "if(location.hash==='#stars')document.querySelector('.lbt button[data-t=stars]').click()</script>")
    how = "".join(f"<li>{h.format(d=N.KOL_DAYS)}</li>" for h in t["how"])
    from ops import drustveni   # the notice of a paused refresh (ops/drustveni; nothing since 27.11.)
    body = (f"<section class=ph1><div class=eyebrow>MemeSonar</div><h1>{t['lb_h1']}</h1>{_lb_answer(lang, fol.get('total'))}"
            f"<p class=lead>{t['lb_lead']}</p>{_staro_html(lang)}"
            f"</section>{drustveni.public_notice(lang)}{tabs}<h2 class=s>{t['how_h']}</h2><ul class=how>{how}</ul>"
            f"<h2 class=s>{x['why_h']}</h2><ul class=how>{why}</ul>{cmp}"
            f"<div class=lock><p>{t['lb_lock']}</p><a class='btn sm' href={t['home']}#pristup>{t['cta']}</a></div>"
            + core_links("influencer", lang, skip={t["prof"] + r["handle"] for r in star_rows + rising})
            + f"<style>{KP.CSS}</style>" + js)
    # the description counts the accounts that are ordered by a result, not the ones still under "too few measured
    # calls" (review 8.12.: the number in the description is the number of accounts the page gives a result for)
    n_ranked = sum(1 for r in star_rows + rising if fs[r["handle"]].get("enough"))
    return _shell(lang, t["lb_title"], _bez_dnevno(t["lb_desc"].format(n=n_ranked), lang), "/influencers", "/hr/influenceri", body)


def _staro_html(lang):
    """25.12.: the dated sentence while the influencers' new posts do not arrive (ui/xsvjeze); "" otherwise."""
    from ui import xsvjeze
    n = xsvjeze.napomena("influenceri", lang)
    return f"<p class='mut x-staro'>{esc(n)}</p>" if n else ""


def _bez_dnevno(text, lang):
    """The text without its last sentence "Updated daily." while that is not true."""
    from ui import xsvjeze
    if xsvjeze.za_sada("influenceri"):
        return text
    return text.removesuffix("Osvježava se svaki dan." if lang == "hr" else "Updated daily.").rstrip()


def profile(handle, lang):
    """HTML of one influencer page, or None (unknown, bot, too few calls)."""
    if not HANDLE.fullmatch(handle or ""):
        return None
    t = L[lang]
    rows = influencers()
    me = next((r for r in rows if r["handle"].lower() == handle.lower()), None)
    if not me:
        return None
    h, s = me["handle"], me["s"]
    con = _con()
    if con is None:
        return None
    cut = int(time.time()) - PUBLIC_DELAY_S
    from ui import kolprati as KP
    try:
        try:
            fresh = con.execute("SELECT COUNT(DISTINCT token) FROM calls WHERE handle=? AND kind='call' AND ts >= ?",
                                (h, cut)).fetchone()[0]
        except sqlite3.OperationalError:
            fresh = 0
        # 8.12. (revizija, prijedlog 9): the first screen's numbers (ui/kolprati: the leaderboard's own computation)
        det = KP.detail(con, h)
    finally:
        con.close()
    honest = honest_block(h, lang, me)
    clean = honest["calls"]
    # 8.12. (audit influenceri-6/7): ONE sample on the whole page, the clean calls (first call per token) of
    # honest_block. Gone: the legacy cards (score, +50 % wick hit rate, 24 h peak, 'rug' flag, "Calls measured" of
    # kols.stats), "Does the market listen?" over first_by_kol rows, and the recent-calls table of the last 25 posts
    # with no outcome, repeats and dust market caps.
    enough = honest["enough"]
    lifts = [c["vol_lift"] for c in clean if c.get("vol_lift") is not None]
    r1 = [c["r1h"] for c in clean if c["r1h"] is not None]
    views = sorted(c["views"] for c in clean if c.get("views"))
    inf_rows = [(t["inf"][0], _pct(sum(1 for x in lifts if x >= 2) / len(lifts)) if lifts and enough else "–"),
                (t["inf"][1], _pct(sum(1 for x in r1 if x > 0) / len(r1)) if r1 and enough else "–"),
                (t["inf"][2], _int(views[len(views) // 2], lang) if views else "–")]
    inf_html = ("<div class=tw><table><tbody>" + "".join(f"<tr><td>{a}</td><td class=n><b>{b}</b></td></tr>"
                                                      for a, b in inf_rows) + "</tbody></table></div>")
    from kvaliteta import zdravlje   # 25.12.: a token that looks staged is on no list; the account's figures keep it
    calls = zdravlje.bez(clean)[:200]   # 8.12.: "svi pozivi" under "Više" (long tables page themselves, ui/secnav)
    # 21.12. (značajke, svjedodzba): the report card (what happened 1 hour, 1 day and 7 days after the call) and the
    # dated "listed by Bubblemaps" fact, both OFF unless the owner sets the switch: SVJEDODZBA_JAVNO names the handles
    # whose page gets the line, the card and the "7 d" column; SVJEDODZBA_OZNAKA=javno shows the fact on a listed
    # account. With both unset nothing of ui/svjedodzba runs and the page is byte for byte what it was. Title,
    # description, canonical, JSON-LD and the noindex rule never change.
    sv, sv_c7, sv_line, sv_mark, sv_card, sv_now = None, {}, "", "", "", int(time.time())
    if os.environ.get("SVJEDODZBA_JAVNO") or os.environ.get("SVJEDODZBA_OZNAKA"):
        try:
            from ui import svjedodzba as _sv
            sv_mark = _sv.mark(h, lang) if _sv.oznaka() == "javno" else ""
            if _sv.javno(h):
                sv_c7 = _sv.seven(h)
                sv_called = None
                con7 = _con()
                if con7 is not None:
                    try:
                        sv_called = _sv.called(con7, h, clean, sv_c7, sv_now)
                    finally:
                        con7.close()
                sv_line = _sv.line(clean, sv_c7, lang, sv_now)
                sv_card = _sv.card(clean, sv_c7, sv_called, lang, sv_now, marked=bool(sv_mark))
                sv = _sv
        except Exception:  # noqa: BLE001 - the page never breaks on this block: it renders as before
            sv, sv_line, sv_mark, sv_card = None, "", "", ""
    slugs = coin_slugs({c["token"] for c in clean})
    crow = []
    for c in calls:
        d = time.strftime("%Y-%m-%d", time.gmtime(c["ts"]))
        post = (f"<a href=\"{esc(c['url'])}\" target=_blank rel=\"nofollow noopener\">{t['post']} ↗</a>"
                if c["url"] and str(c["url"]).startswith("https://") else "–")
        sym_c = esc(_sym(c["symbol"], c["token"]))
        sym_c = (f"<a href=\"{C[lang]['prof']}{slugs[c['token']]}\">{sym_c}</a>" if c["token"] in slugs else sym_c)
        crow.append(f"<tr><td class=mut>{d}</td><td><b>{sym_c}</b></td>"
                    f"<td class=n>{_usd(c['mcap0'], lang)}</td>"
                    + "".join(f"<td class='n {_cls(c[k])}'>{_pct(c[k], True)}</td>" for k in ("r1h", "r24h"))
                    + (sv.col7(c, sv_c7, lang, sv_now) if sv else "")
                    + f"<td class='n {_cls(c['max24'])}'>{_pct(c['max24'], True)}</td>"
                    + f"<td>{post}</td></tr>")
    ch = "".join(f"<th{' class=n' if 1 < j < 6 else ''}>{x}</th>" for j, x in enumerate(t["ccols"]))
    if sv:
        ch = "".join(f"<th{' class=n' if 1 < j < 7 else ''}>{x}</th>" for j, x in enumerate(t["ccols7"]))
    calls_html = (f"<div class=tw><table><thead><tr>{ch}</tr></thead><tbody>{''.join(crow)}</tbody></table></div>"
                  if crow else f"<p class=mut>{t['none']}</p>")
    lock = (f"<div class=lock><p>{t['locked'].format(n=fresh)}</p><a class='btn sm' href={t['home']}#pristup>"
            f"{t['cta']}</a></div>")
    idx = rows.index(me)
    near = [r for r in rows[max(0, idx - 4):idx + 5] if r is not me][:8]
    board = clean_board()   # 8.12. (audit influenceri-2): a score only next to an account that has a rank
    sim = "".join(f"<a href=\"{t['prof']}{r['handle']}\">@{esc(r['handle'])}"
                  + (f" · {r['score']:.0f}" if is_ranked(board.get(r["handle"].lower())) else "") + "</a>" for r in near)
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    # 3.12. (SEO: crawled, not indexed): a summary written from this account's own numbers, the account against the
    # median one, every call on a timeline, the follow-every-call simulator, the coins it called, a visible FAQ and the
    # date the data last changed. All from the calls honest_block already read (no new query but the slug lookup).
    from ui import bogatije as B
    s, basev = honest["stats"], honest["base"]
    newest = max([c["ts"] for c in clean], default=None)
    upd_ts = min(int(time.time()), newest + PUBLIC_DELAY_S) if newest else None
    agg = {}
    for c in clean:
        a = agg.setdefault(c["token"], {"sym": _sym(c["symbol"], c["token"]), "k": 0, "r": [], "ts": 0})
        a["k"] += 1
        a["ts"] = max(a["ts"], c["ts"])
        if c["r24h"] is not None:
            a["r"].append(c["r24h"])
    called = sorted(((tok, a) for tok, a in agg.items() if tok in slugs), key=lambda x: -x[1]["ts"])[:12]
    bt = B.T[lang]
    coin_items = [(f"{C[lang]['prof']}{slugs[tok]}",
                   (bt["coin_chip"] if a["r"] else bt["coin_chip1"]).format(sym=esc(a["sym"]), k=a["k"],
                                                                         med=_pct(B.median(a["r"]), True)))
                  for tok, a in called]
    summary_p = B.profile_summary(h, s, clean, basev, lang, P2[lang]["sess"])
    kt = KP.TXT[lang]
    # the chart of first calls: a dot per token, its height the result a day later, hollow when the post is gone
    pts = [{"ts": c["ts"], "r24h": c["r24h"], "r1h": c["r1h"], "sym": _sym(c["symbol"], c["token"]),
            "deleted": bool(c.get("deleted_ts"))} for c in clean]
    note = kt["chart_note"]
    if pts and min(p["ts"] for p in pts) < KP.window()[0]:   # the first screen counts the window, the chart every call
        note += " " + kt["chart_all"].format(d=det["days"])
    chart = B.scatter("p", pts, lang, title=kt["chart_h"], note=note, gone=(kt["chart_del"], kt["chart_gone"]))
    rich = B.compare(h, s, basev, lang) + (B.simulator("p", clean, lang) if s["enough"] else "")
    # who calls the same tokens at the same time: only accounts with a public profile (never a wallet or a channel)
    fol = follow()
    pub = known_handles()
    tog = [(pub[o.lower()], k) for o, k in KP.together(fol["by"], fol["low"].get(h.lower(), h)) if o.lower() in pub]
    tog_html = (f"<h2 class=s id=together>{kt['tog_h']}</h2><p class=mut>{kt['tog'].format(d=det['days'])}</p>"
                "<div class=chips>" + "".join(f"<a href=\"{t['prof']}{o}\">@{esc(o)} ({k})</a>" for o, k in tog)
                + "</div>") if tog else ""
    links = [("calls", kt["more_links"][0])] + ([("together", kt["more_links"][1])] if tog else []) + [
        ("method", kt["more_links"][2])]
    if sv:
        links = [("card", sv.TXT[lang]["link"])] + links
    first, rest = KP.first_screen(det, lang, links)
    qa = [(f["name"], esc(f["acceptedAnswer"]["text"])) for f in honest["faq"]]
    qa += B.profile_qa(h, s, clean, [(a["sym"], a["k"]) for _tok, a in called], lang)
    faq_html, faq_ld = B.faq(qa, B.T[lang]["faq_h"].format(h=esc(h))) if s["enough"] else ("", "")
    page = {"@context": "https://schema.org", "@type": "ProfilePage",
            "mainEntity": {"@type": "Person", "name": me["name"] or h, "alternateName": "@" + h,
                           "sameAs": [f"https://x.com/{h}"]},
            "url": f"{base}{t['prof']}{h}"}
    if upd_ts:
        page["dateModified"] = B.iso(upd_ts)
    jsonld = ('<script type="application/ld+json">' + json.dumps(page).replace("</", "<\\/") + "</script>"
              + faq_ld)   # 10.11. (pregled)
    staro = _staro_html(lang)
    lock_txt = P2[lang]["lock"].format(n=fresh)
    if staro:   # "0 new calls in the last 24 hours" would say he went quiet, when we did not read him
        lock_txt = lock_txt.split(". ", 1)[1]
    lock = (f"<div class=lock><p>{lock_txt}</p><a class='btn sm' href={t['home']}#pristup>"
            f"{t['cta']}</a></div>")
    # two screens: the verdict with its three numbers and reasons, then the chart of first calls; everything the page
    # had before (and "Brojke", who they call with, the method) is one tap below, in the same HTML
    more = (KP.numbers_block(rest, lang)
            + (f"<h2 class=s>{bt['sum_h']}</h2><p class=rq-sum>{summary_p}</p>" if summary_p else "")
            + f"<p>{honest['verdict']}</p>{honest['html']}{rich}"
            f"<h2 class=s>{t['inf_h']}</h2>{inf_html}{sv_card}<h2 class=s id=calls>{t['calls_h']}</h2><p class=mut>{t['calls_note']}</p>"
            f"{calls_html}" + B.chips(bt["coins_h"].format(h=esc(h)), coin_items, bt["coins_note"]) + tog_html
            + KP.method_block(lang) + faq_html)
    body = (f"<section class=ph1><div class=crumb><a href={t['lb']}>{t['back']}</a></div>"
            f"<h1>@{esc(h)}{(' <span class=mut style=font-weight:500>' + esc(me['name']) + '</span>') if me['name'] and not BAD.search(me['name']) else ''}</h1>"
            f"<p class=mut>{honest['who']}</p>{B.updated(upd_ts, lang)}{staro}</section>"
            + first + sv_line + sv_mark + chart
            + f"<details class=fp-more id=more><summary>{kt['more']}: {', '.join(x for _a, x in links)}</summary>{more}</details>"
            + lock
            + (f"<h2 class=s>{t['similar']}</h2><div class=chips>{sim}</div>" if sim else "")
            + B.next_links(lang) + B.assets() + f"<style>{KP.CSS}</style>" + KP.JS)
    return _shell(lang, honest["title"], honest["desc"], f"/influencer/{h}", f"/hr/influencer/{h}", body, jsonld=jsonld,
                  noindex=not honest["enough"])


SLUG_CHUNK = 400


def known_handles():
    """{lowercase handle: handle} of the public influencer profiles (the shared rows); {} when kol.db cannot say."""
    try:
        return {x["handle"].lower(): x["handle"] for x in influencers()}
    except Exception as e:  # noqa: BLE001 - links are an extra
        print(f"public: profili: {type(e).__name__}: {e}"[:200], flush=True)
        return {}


def coin_slugs(mints):
    """{mint: slug} of the coins among `mints` that have a page worth linking: a ranked top 100 coin (public.db) or a
    token page with enough data (tokenstranice.db). Two primary-key lookups in chunks; {} when either file is missing."""
    mints = [m for m in mints if m]
    out = {}
    if mints:
        from kvaliteta import zdravlje
        lose = zdravlje.javno_skriveni(mints)   # 25.12.: their public pages are closed, so nothing links there
        mints = [m for m in mints if m not in lose]
    if not mints:
        return out
    try:
        from ui import coins as K
        con = K._ro(K.DB)
        if con is not None:
            try:
                for i in range(0, len(mints), SLUG_CHUNK):
                    part = mints[i:i + SLUG_CHUNK]
                    out.update({m: s for m, s in con.execute(
                        f"SELECT mint, slug FROM coins WHERE rank IS NOT NULL AND slug IS NOT NULL AND mint IN "
                        f"({','.join('?' * len(part))})", part)})
            finally:
                con.close()
    except Exception as e:  # noqa: BLE001 - links are an extra, the profile never breaks for them
        print(f"public: slugovi coina: {type(e).__name__}: {e}"[:200], flush=True)
    rest = [m for m in mints if m not in out]
    if rest:
        try:
            from tokenstranice import store as TS
            con = TS.ro()
            if con is not None:
                try:
                    for i in range(0, len(rest), SLUG_CHUNK):
                        part = rest[i:i + SLUG_CHUNK]
                        out.update({m: s for m, s in con.execute(
                            f"SELECT mint, slug FROM pages WHERE enough=1 AND slug IS NOT NULL AND mint IN "
                            f"({','.join('?' * len(part))})", part)})
                finally:
                    con.close()
        except Exception as e:  # noqa: BLE001
            print(f"public: slugovi tokena: {type(e).__name__}: {e}"[:200], flush=True)
    return {m: s for m, s in out.items() if s and re.fullmatch(r"[a-z0-9\-]{1,40}", s)}


def honest_block(handle, lang, me=None, kind="x"):
    """The tradable-outcome section of a profile (ui/kolstats.py): who/verdict lines, cards, month table, best/worst,
    sessions, FAQ JSON-LD, title and description. kind 'x' (X account) or 'tg' (Telegram channel)."""
    from ui import kolstats as KS
    p = P2[lang]
    con = _con()
    calls = []
    if con is None:
        s, basev = KS.stats([]), {"accounts": 0}
    else:
        try:
            calls = KS.clean_calls(con, handle)
            s = KS.stats(calls)
            basev = KS.baseline(con)
        finally:
            con.close()
    pct = KS.pct
    label = handle[3:] if handle.startswith("tg:") else handle
    verdict = KS.verdict(s, basev, lang)
    since = time.strftime("%d.%m.%Y", time.gmtime(s["since"])) if s["since"] else "–"
    name = me and me.get("name") and not BAD.search(me["name"])
    if kind == "x":
        who = p["who"].format(h=esc(label), name=(" · " + esc(me["name"])) if name else "",
                              f=_int((me or {}).get("followers"), lang), since=since)
    else:
        members = "members" if lang == "en" else "članova"
        since_w = "calls measured since" if lang == "en" else "pozive mjerimo od"
        who = f"<b>t.me/{esc(label)}</b>" + ((" · " + esc(me["name"])) if name else "")
        if me and me.get("followers"):
            who += f" · {_int(me.get('followers'), lang)} {members}"
        who += f" · {since_w} {since}"
    # 8.12. (review, audit influenceri-4): below the minimum sample only the count is shown ("100 %" of one call
    # said nothing); the shares appear once the account has enough clean calls
    vals = ((s["n"], pct(s["up1h"]), pct(s["hit15"]), pct(s["med24"], True), pct(s["rug"])) if s["enough"]
            else (s["n"], "–", "–", "–", "–"))
    cards = "".join(f"<div class=card><b>{v}</b><span>{lab}</span></div>" for v, lab in zip(vals, p["hcards"]))
    parts = [f"<h2 class=s>{p['h_h']}</h2><p class=mut>{p['h_note']}</p>"
             f"<div class='cards c5'>{cards}</div>"]
    if not s["enough"]:
        parts.append(f"<div class=card><b style='font-size:20px'>{p['few']}</b><span>{p['few_note'].format(m=KS.MIN_CLEAN)}</span></div>")
    else:
        if basev.get("accounts"):
            parts.append(f"<h2 class=s>{p['base_h']}</h2><p>" + p["base"].format(
                a=basev["accounts"], up=pct(basev.get("up1h")), hit=pct(basev.get("hit15")),
                med=pct(basev.get("med24"), True)) + "</p>")
        if s["months"]:
            rows = "".join(f"<tr><td>{m['month']}</td><td class=n>{m['n']}</td><td class=n>{pct(m['hit15'])}</td>"
                           f"<td class='n {_cls(m['med24'])}'>{pct(m['med24'], True)}</td><td class=n>{pct(m['rug'])}</td></tr>"
                           for m in reversed(s["months"]))
            head = "".join(f"<th{' class=n' if i else ''}>{c}</th>" for i, c in enumerate(p["mcols"]))
            parts.append(f"<h2 class=s>{p['months_h']}</h2><div class=tw><table><thead><tr>{head}</tr></thead>"
                         f"<tbody>{rows}</tbody></table></div>")
        if s["best"] and s["worst"]:
            def _row(lab, c):
                return (f"<tr><td>{lab}</td><td><b>{esc(_sym(c['symbol'], c['token']))}</b></td>"
                        f"<td class=mut>{time.strftime('%Y-%m-%d', time.gmtime(c['ts']))}</td><td class=n>{_usd(c['mcap0'], lang)}</td>"
                        f"<td class='n {_cls(c['r24h'])}'>{pct(c['r24h'], True)}</td></tr>")
            parts.append(f"<h2 class=s>{p['best_h']}</h2><div class=tw><table><tbody>{_row(p['best'], s['best'])}"
                         f"{_row(p['worst'], s['worst'])}</tbody></table></div>")
        if s["sessions"]:
            tot = sum(s["sessions"].values()) or 1
            sess = "".join(f"<tr><td>{p['sess'][k]}</td><td class=n><b>{pct(v / tot)}</b></td></tr>"
                           for k, v in sorted(s["sessions"].items(), key=lambda kv: -kv[1]) if k in p["sess"])
            parts.append(f"<h2 class=s>{p['sess_h']}</h2><div class=tw><table><tbody>{sess}</tbody></table></div>")
    rugn = round((s["rug"] or 0) * s["n"])
    faq = [{"@type": "Question", "name": q.format(h=label),
            "acceptedAnswer": {"@type": "Answer", "text": a.format(h=label, verdict=verdict, hit=pct(s["hit15"]), n=s["n"],
                                                                   bhit=pct(basev.get("hit15")), rug=pct(s["rug"]), rugn=rugn)}}
           for q, a in p["faq"]] if s["enough"] else []
    jsonld = ('<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", "@type": "FAQPage",
                                                                  "mainEntity": faq}).replace("</", "<\\/")
              + "</script>") if faq else ""   # 10.11. (pregled): a name or answer with </script> cannot close the tag
    title = p["title"].format(h=label)
    if s["enough"]:
        desc = p["desc"].format(h=label, n=s["n"], up=pct(s["up1h"]), hit=pct(s["hit15"]), med=pct(s["med24"], True),
                                rug=pct(s["rug"]))
    else:
        desc = p["desc_few"].format(h=label, n=s["n"])
    if kind == "x":
        desc = _bez_dnevno(desc, lang)
    return {"stats": s, "base": basev, "verdict": verdict, "who": who, "html": "".join(parts), "jsonld": jsonld,
            "title": title, "desc": desc, "enough": s["enough"], "calls": calls, "faq": faq}


# One list of public sections, used by the nav, the mobile menu, the footer and the landing page "Explore" block.
# (path, short nav label, footer label, one-line description). New public clusters: add one row per language here.
SECTIONS = {
    "en": [("/solana-meme-coins", "Meme coins", "Solana meme coins", "Top 100 Solana meme coins with charts and safety checks"),
           ("/influencers", "Influencers", "Crypto influencers", "Every influencer call measured: hit rate, rugs, late calls"),
           ("/telegram-channels", "Telegram", "Crypto Telegram channels", "Crypto Telegram channels and their follower counts, updated weekly"),
           ("/glossary", "Glossary", "Crypto glossary", "Crypto and meme coin terms explained in plain words"),
           ("/blog", "Blog", "Blog", "Guides on wallet tracking, copy trading and rug pulls, with our data"),
           ("/best-crypto-tools", "Tools", "Best crypto tools", "Wallet trackers, trading bots, wallets, rug checkers and APIs compared, with prices")],
    "hr": [("/hr/solana-meme-coini", "Meme coini", "Solana meme coini", "Top 100 Solana meme coina s grafovima i sigurnosnom provjerom"),
           ("/hr/influenceri", "Influenceri", "Kripto influenceri", "Svaki poziv influencera izmjeren: pogodak, rugovi, kasni pozivi"),
           ("/hr/telegram-kanali", "Telegram", "Kripto Telegram kanali", "Kripto Telegram kanali i broj njihovih pratitelja, svaki tjedan"),
           ("/hr/rjecnik", "Rječnik", "Kripto rječnik", "Kripto i meme coin pojmovi objašnjeni jednostavno"),
           ("/hr/blog", "Blog", "Blog", "Vodiči o praćenju novčanika, copy tradingu i rug pullovima, s našim podacima"),
           ("/hr/najbolji-kripto-alati", "Alati", "Najbolji kripto alati", "Usporedba alata za praćenje novčanika, botova, novčanika, provjere ruga i API-ja, s cijenama")],
}


CORE_LINKS_H = {"coin": {"en": "More tokens we track with enough of our own data",
                         "hr": "Još tokena koje pratimo s dovoljno naših podataka"},
                "macro": {"en": "Macro influencers with the most scored calls",
                          "hr": "Makro influenceri s najviše ocijenjenih poziva"},
                "influencer": {"en": "Influencers with the most measured calls",
                               "hr": "Influenceri s najviše izmjerenih poziva"}}


def core_links(section, lang, skip=()):
    """23.11. (SEO): crawlable links to the core pages of a section (ui/seoindex) that this hub does not link yet,
    so every page in the sitemap is one click from a hub; "" when there are none."""
    try:
        from ui import seoindex
        paths = [p for p in seoindex.section_paths(section, lang) if p not in skip]
        if section == "coin":   # 23.12.: a token that looks staged is not offered here (25.12.: its public pages are closed)
            paths = _bez_nezdravih(paths)
    except Exception as e:  # noqa: BLE001
        print(f"seo: poveznice jezgre: {type(e).__name__}: {e}"[:200], flush=True)
        return ""
    if not paths:
        return ""
    chips = "".join(f"<a href=\"{esc(p)}\">{esc(('@' if section != 'coin' else '') + p.rsplit('/', 1)[1])}</a>"
                    for p in paths)
    return f"<h2 class=s>{CORE_LINKS_H[section][lang]}</h2><div class=chips>{chips}</div>"


def _bez_nezdravih(paths):
    """The coin pages without the tokens the health rule found unhealthy; on any error the list as it is."""
    try:
        from kvaliteta import zdravlje
        from tokenstranice import store as TS
        po = {s: m for m, s in TS.slugs_by_mint().items()}
        mints = {p: po.get(p.rsplit("/", 1)[1]) for p in paths}
        lose = zdravlje.javno_skriveni([m for m in mints.values() if m])
        return [p for p in paths if mints[p] not in lose]
    except Exception as e:  # noqa: BLE001
        print(f"zdravlje: poveznice: {type(e).__name__}: {e}"[:200], flush=True)
        return paths


def nav_links(lang):
    from ui import sitenav
    return sitenav.nav(lang)


def mobile_menu(lang):
    from ui import sitenav
    return sitenav.mobile(lang)


def explore(lang):
    from ui import sitenav
    return sitenav.explore(lang)


def _nav_css():
    from ui import sitenav
    return sitenav.CSS


NAV_CSS = ""   # kept for imports; the CSS lives in ui/sitenav.py


def _foot_extra(lang):
    """28.11.: prices, methodology, the free check and the cookie settings under every public page."""
    from analytics import ga4
    links = ((("Pricing", "/pricing"), ("Methodology", "/methodology"), ("Check an influencer", "/check-influencer"))
             if lang == "en" else (("Cijene", "/hr/cijene"), ("Metodologija", "/hr/metodologija"),
                                   ("Provjeri influencera", "/hr/provjeri-influencera")))
    return ("<p class=ns-foot style='display:flex;flex-wrap:wrap;justify-content:center;gap:6px 18px;margin:0 0 12px'>"
            + "".join(f"<a href={h}>{esc(n)}</a>" for n, h in links) + ga4.settings_link(lang) + "</p>")


def _foot_links(lang):
    from ui import sitenav
    return sitenav.footer(lang)


def _seo_extra(fn):
    """Internal links from ui/coinseo.py ('' if that module fails, so the coin pages never break)."""
    try:
        from ui import coinseo
        return fn(coinseo)
    except Exception as e:  # noqa: BLE001
        print(f"coinseo: {e}", flush=True)
        return ""


def _tp(fn, default=""):
    """15.11.: the token pages (ui/tokenstranica.py: midcap pages, extra sections of the coin page); `default` if that
    module fails, so the coin pages never break."""
    try:
        from ui import tokenstranica
        return fn(tokenstranica)
    except Exception as e:  # noqa: BLE001
        print(f"tokenstranica: {type(e).__name__}: {e}"[:200], flush=True)
        return default


def _seo_robots():
    out = ()
    for mod in ("coinseo", "marketpub"):
        try:
            out += tuple(importlib.import_module(f"ui.{mod}").ROBOTS)
        except Exception:  # noqa: BLE001
            pass
    return out


# 23.11. (SEO): every Allow line with one real address it opens (tests/test_seo_indeks_offline renders each one).
# Noindex sections stay crawlable on purpose: Google has to fetch a page to read its noindex (or its 410).
ROBOTS_ALLOW = (
    ("/$", "/"), ("/hr$", "/hr"), ("/sitemap.xml", "/sitemap.xml"),
    ("/favicon", "/favicon.ico"), ("/apple-touch-icon.png", "/apple-touch-icon.png"), ("/icon-", "/icon-192.png"),
    ("/site.webmanifest", "/site.webmanifest"), ("/static/landing/", None), ("/img/t/", None),
    ("/influencers", "/influencers"), ("/influencer/", None), ("/hr/influenceri", "/hr/influenceri"),
    ("/hr/influencer/", None), ("/solana-meme-coins", "/solana-meme-coins"),
    ("/hr/solana-meme-coini", "/hr/solana-meme-coini"), ("/coin/", None), ("/hr/coin/", None),
    ("/glossary", "/glossary"), ("/hr/rjecnik", "/hr/rjecnik"), ("/blog", "/blog"), ("/hr/blog", "/hr/blog"),
    ("/best-crypto-tools", "/best-crypto-tools"), ("/hr/najbolji-kripto-alati", "/hr/najbolji-kripto-alati"),
    ("/telegram-channels", "/telegram-channels"), ("/telegram/", None), ("/hr/telegram-kanali", "/hr/telegram-kanali"),
    ("/hr/telegram/", None), ("/autopilot$", "/autopilot"), ("/hr/autopilot$", "/hr/autopilot"),
    ("/pricing$", "/pricing"), ("/hr/cijene$", "/hr/cijene"), ("/check-influencer$", "/check-influencer"),   # 28.11.
    ("/hr/provjeri-influencera$", "/hr/provjeri-influencera"), ("/methodology$", "/methodology"),
    ("/hr/metodologija$", "/hr/metodologija"),
)


def robots():
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    return ("User-agent: *\n" + "".join(f"Allow: {p}\n" for p, _ex in ROBOTS_ALLOW)
            + "".join(f"Allow: {p}\n" for p in _seo_robots()) + _makroinf_robots() + _makrosit_robots()
            + "Disallow: /\n\n"
            f"Sitemap: {base}/sitemap.xml\n")


APP_ROBOTS = "User-agent: *\nDisallow: /\n"   # the app host (APP_URL): nothing of it belongs in search


def _makroinf_robots():
    """15.11. (makroinf/): the macro influencer pages' Allow lines, only while the owner switch makroinf_javno is on."""
    try:
        from makroinf import public as mpub
        return mpub.robots_lines()
    except Exception:  # noqa: BLE001
        return ""


def _makroinf_page(path):
    """15.11. (makroinf/): fn() for /macro-influencers, /macro-influencer/<h> and the Croatian twins, else None. While
    the owner switch makroinf_javno is off the fn answers None, so the page is a 404."""
    try:
        from makroinf import public as mpub
        return mpub.match(path)
    except Exception as e:  # noqa: BLE001
        print(f"makroinf javno: {type(e).__name__}: {e}", flush=True)
        return None


def sitemap():
    """23.11. (SEO, vlasnik: "smanjiš sitemapu, staviš samo relevantne stranice"): only the core of ui/seoindex.py
    (hubs, editorial pages, the capped data pages), never anything else. lastmod is the day the page's content or data
    last changed (no lastmod where we cannot say), never a future day."""
    from ui import seoindex
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for en, hr, pr, mod in seoindex.core_urls():   # a page without a Croatian twin gets no alternates
        alt = (f'<xhtml:link rel="alternate" hreflang="en" href="{base}{en}"/>'
               f'<xhtml:link rel="alternate" hreflang="hr" href="{base}{hr}"/>'
               f'<xhtml:link rel="alternate" hreflang="x-default" href="{base}{en}"/>') if hr else ""
        last = f"<lastmod>{mod}</lastmod>" if mod else ""
        for loc in (en, hr) if hr else (en,):
            out.append(f"<url><loc>{base}{loc}</loc>{last}<priority>{pr}</priority>{alt}</url>")
    try:   # 4.12. (ui/makrosit): only while the owner's switch MAKRO_INDEX=1 is on
        from ui import makrosit
        listed = "".join(out)
        for en, hr, pr in makrosit.urls():
            if f"<loc>{base}{en}</loc>" in listed:
                continue
            alt = (f'<xhtml:link rel="alternate" hreflang="en" href="{base}{en}"/>'
                   f'<xhtml:link rel="alternate" hreflang="hr" href="{base}{hr}"/>'
                   f'<xhtml:link rel="alternate" hreflang="x-default" href="{base}{en}"/>')
            for loc in (en, hr):
                out.append(f"<url><loc>{base}{loc}</loc><priority>{pr}</priority>{alt}</url>")
    except Exception as e:  # noqa: BLE001
        print(f"makrosit: sitemap: {type(e).__name__}: {e}"[:200], flush=True)
    out.append("</urlset>")
    return "\n".join(out)


def _bnb_page(path):
    """29.11.: fn() of a public BNB Chain page (ui/bnbmreza), else None."""
    try:
        from ui import bnbmreza
        return bnbmreza.public_route(path)
    except Exception as e:  # noqa: BLE001
        print(f"bnbmreza: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def _longtail_page(path):
    """2.12.: fn() of a Graduation Survival page (ui/longtailpub), else None."""
    try:
        from ui import longtailpub
        return longtailpub.public_route(path)
    except Exception as e:  # noqa: BLE001
        print(f"longtailpub: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def _makrosit_page(path):
    """4.12.: fn() of the Macro situation page (ui/makrosit), else None."""
    try:
        from ui import makrosit
        return makrosit.public_route(path)
    except Exception as e:  # noqa: BLE001
        print(f"makrosit: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def _makrosit_indexed(path):
    """4.12.: the Macro situation page while the owner's switch MAKRO_INDEX=1 is on (ui/seoindex is not touched: the
    switch adds the page next to its core here, in robots.txt and the sitemap, and in run_ui's X-Robots-Tag)."""
    try:
        from ui import makrosit
        return makrosit.is_public(path) and makrosit.index_on()
    except Exception:  # noqa: BLE001
        return False


def _makrosit_robots():
    """4.12. (ui/makrosit): its Allow lines, only while the owner's switch MAKRO_INDEX=1 is on."""
    try:
        from ui import makrosit
        return makrosit.robots_lines()
    except Exception:  # noqa: BLE001
        return ""


def _bnb_switch(lang):
    """29.11.: the network switch (Solana | BNB Chain) on the Solana coin list (8.12.: not on a single coin's page);
    '' if that module fails."""
    try:
        from ui import bnbmreza
        return bnbmreza.public_switch(lang, "sol")
    except Exception:  # noqa: BLE001
        return ""


def _seo_page(path):
    """Coin SEO pages (price prediction, how to buy, rug check, daily lists) from ui/coinseo.py and the market pages
    from ui/marketpub.py, or None."""
    for mod in ("coinseo", "marketpub"):
        try:
            fn = importlib.import_module(f"ui.{mod}").match(path)
        except Exception as e:  # noqa: BLE001
            print(f"{mod}: {e}", flush=True)
            fn = None
        if fn:
            return fn
    return None


GONE = b"410 Gone\n"   # 23.11. (SEO): Telegram channel pages off the filtered list; 25.12.: coins (ui/zatvoreno)


_ROBOTS_META = re.compile(r"<meta name=[\"']?robots[\"']?", re.I)


def policy(path, html):
    """The page as ui/seoindex decides: a page outside the core gets <meta name=robots content="noindex,follow">
    (once; a page that already says noindex by itself keeps it). Every public page built here passes through this."""
    from ui import seoindex
    if seoindex.indexable(path) or _ROBOTS_META.search(html.split("</head>", 1)[0]) or _makrosit_indexed(path):
        return html
    return html.replace("<meta charset=utf-8>", '<meta charset=utf-8>\n<meta name=robots content="noindex,follow">', 1) \
        if "<meta charset=utf-8>" in html else html.replace("<head>", '<head><meta name=robots content="noindex,follow">', 1)


def _makroinf_sync():
    """15.11. (vlasnik: "... osvježavati i stranice koje vide korisnici i Google"): after a macro influencer scoring (or
    a flip of the switch makroinf_javno) the cached macro pages, the sitemap and robots.txt are dropped here
    (makroinf/web.sync; one look at makroinf.db per 20 s at most)."""
    try:
        from makroinf import web
        if web.sync():   # 23.11.: the macro section of the indexed core follows the new scores / the switch
            from ui import seoindex
            seoindex.poke()
    except Exception as e:  # noqa: BLE001 - the copies then simply live out CACHE_S
        print(f"makroinf javno: osvježavanje: {type(e).__name__}: {e}"[:200], flush=True)


def route(path, gate=False):
    """(code, body bytes, content type) for a public path, or None when the path is not public.
    gate: a visitor's request (run_ui, not logged in): a page that is not cached is built only with a slot of
    ui/javniteret (at most UI_PUBLIC_BUILDS at once, none above UI_MEM_SHED_MB), else (503, tiny body, text/plain)
    and run_ui adds Retry-After. The same path asked by several visitors at once is built once (23.11., hitno)."""
    from ui import zatvoreno
    if zatvoreno.is_closed(path):   # 25.12.: a token that looks staged has no public page (before any build or cache)
        return 410, GONE, "text/plain"
    if path in ("/robots.txt", "/sitemap.xml"):
        fn, ctype = (robots, "text/plain") if path == "/robots.txt" else (sitemap, "application/xml")
    elif path in ("/solana-meme-coins", "/hr/solana-meme-coini"):
        lang = "en" if path == "/solana-meme-coins" else "hr"
        fn, ctype = (lambda: coin_list(lang)), "text/html"
    elif _seo_page(path):
        fn, ctype = _seo_page(path), "text/html"
    elif _bnb_page(path):   # 29.11. (ui/bnbmreza): BNB Chain list and coin pages, noindex, not in the sitemap
        fn, ctype = _bnb_page(path), "text/html"
    elif _longtail_page(path):   # 2.12. (ui/longtailpub, Long Tail hackathon): noindex, not in the sitemap
        fn, ctype = _longtail_page(path), "text/html"
    elif _makrosit_page(path):   # 4.12. (ui/makrosit): noindex and out of the sitemap until MAKRO_INDEX=1
        fn, ctype = _makrosit_page(path), "text/html"
    elif re.fullmatch(r"(/hr)?/coin/[^/]+", path):
        lang, slug = ("hr" if path.startswith("/hr") else "en"), path.rsplit("/", 1)[1]
        fn, ctype = (lambda: coin_page(slug, lang) or _tp(lambda T: T.page(slug, lang), None)), "text/html"
    elif path in ("/influencers", "/hr/influenceri"):
        lang = "en" if path == "/influencers" else "hr"
        fn, ctype = (lambda: leaderboard(lang)), "text/html"
    elif _makroinf_page(path):   # 15.11. (makroinf/): 404 while the owner switch makroinf_javno is off
        fn, ctype = _makroinf_page(path), "text/html"
    elif path in ("/telegram-channels", "/hr/telegram-kanali"):
        from ui import telegrampub
        lang = "en" if path == "/telegram-channels" else "hr"
        fn, ctype = (lambda: telegrampub.hub(lang)), "text/html"
    elif re.fullmatch(r"(/hr)?/telegram/[^/]+", path):
        from ui import seoindex, telegrampub
        lang, ch = ("hr" if path.startswith("/hr") else "en"), path.rsplit("/", 1)[1]
        if not seoindex.tg_listed(ch):   # 23.11. (SEO): not a filtered crypto call channel: gone for good, no read
            return 410, GONE, "text/plain"
        fn, ctype = (lambda: telegrampub.profile(ch, lang)), "text/html"
    elif path in ("/glossary", "/hr/rjecnik"):
        lang = "en" if path == "/glossary" else "hr"
        fn, ctype = (lambda: glossary_index(lang)), "text/html"
    elif re.fullmatch(r"/glossary/[^/]+|/hr/rjecnik/[^/]+", path):
        lang, slug = ("hr" if path.startswith("/hr") else "en"), path.rsplit("/", 1)[1]
        fn, ctype = (lambda: glossary_term(slug, lang)), "text/html"
    elif re.fullmatch(r"(/best-crypto-tools|/hr/najbolji-kripto-alati)(/[^/]+)?/?", path):
        from ui import tools
        m = re.fullmatch(r"(/best-crypto-tools|/hr/najbolji-kripto-alati)(?:/([^/]+))?/?", path)
        lang, slug = ("hr" if m.group(1).startswith("/hr") else "en"), m.group(2)
        fn, ctype = ((lambda: tools.page(slug, lang)) if slug else (lambda: tools.index(lang))), "text/html"
    elif re.fullmatch(r"/blog/category/[a-z0-9-]+/?|/hr/blog/kategorija/[a-z0-9-]+/?", path):
        from ui import blog
        lang, slug = ("hr" if path.startswith("/hr") else "en"), path.rstrip("/").rsplit("/", 1)[1]
        fn, ctype = (lambda: blog.category(slug, lang)), "text/html"
    elif re.fullmatch(r"(/hr)?/blog(/[^/]+)?/?", path):
        from ui import blog
        m = re.fullmatch(r"(/hr)?/blog(?:/([^/]+))?/?", path)
        lang, slug = ("hr" if m.group(1) else "en"), m.group(2)
        fn, ctype = ((lambda: blog.page(slug, lang)) if slug else (lambda: blog.index(lang))), "text/html"
    else:
        m = re.fullmatch(r"(/hr)?/influencer/([^/]+)", path)
        if not m:
            return None
        lang, h = ("hr" if m.group(1) else "en"), m.group(2)
        fn, ctype = (lambda: profile(h, lang)), "text/html"
    _makroinf_sync()   # 15.11.: a public page is served: drop the macro copies first if a scoring came since
    now = time.time()
    ttl = _ttl(path)
    with _lock:
        hit = _cache.get(path)
        fresh = bool(hit) and now - hit[0] < ttl
        ev = None if fresh else _inflight.get(path)
        mine = not fresh and ev is None
        if mine:
            ev = _inflight[path] = threading.Event()
    if fresh:
        return hit[1], _raw(hit[2]), ctype
    if hit and path in KEEP_PATHS:   # 23.11. (SEO): the last sitemap / robots.txt at once, rebuilt in the background
        if mine:
            threading.Thread(target=_rebuild, args=(path, fn, ev), daemon=True, name="javno-osvjezi").start()
        return hit[1], _raw(hit[2]), ctype
    if not mine:   # 23.11.: someone builds this very page now: wait for that copy instead of building it again
        ev.wait(60)
        with _lock:
            hit = _cache.get(path)
        if hit:
            return hit[1], _raw(hit[2]), ctype
    try:
        from ui import javniteret
        try:
            with (javniteret.slot() if gate and path not in KEEP_PATHS else contextlib.nullcontext()):
                try:
                    body = fn()
                except Exception as e:  # noqa: BLE001
                    print(f"javna stranica {path} nije uspjela: {e}", flush=True)
                    body = None
        except javniteret.Refused:
            return 503, javniteret.BODY, "text/plain"
        code = 200 if body else 404
        if not body:
            body = not_found_html(path)
        elif ctype == "text/html":
            body = policy(path, body)
        raw = body.encode("utf-8")
        _keep(path, now, code, raw)
        return code, raw, ctype
    finally:
        if mine:
            with _lock:
                _inflight.pop(path, None)
            ev.set()


# 23.11. (hitno): the copies were raw HTML (~54 KB a channel or influencer page, 2,000 of them = ~110 MB in the UI
# process during a crawl) and were all dropped at once past 2,000. Now gzipped (~15 KB), bounded by bytes, the oldest
# copy goes first; the Telegram pages (a list refreshed once in 5-7 days) are kept longer.
CACHE_MAX_MB = float(os.environ.get("PUBLIC_CACHE_MAX_MB") or 24)
TG_CACHE_S = int(os.environ.get("PUBLIC_TG_CACHE_S") or 6 * 3600)
KEEP_PATHS = ("/sitemap.xml", "/robots.txt")
KEEP_S = 3600


def _ttl(path):
    if path in KEEP_PATHS:
        return KEEP_S
    if path.rstrip("/") in ("/macro-situation", "/hr/makro-situacija"):
        # 5.12.: the macro page is rebuilt from stored rows (cheap; makrosit/tumac caches the reading until the
        # database changes), so it is kept only a few minutes: a copy built before the first reading after a deploy
        # used to stay empty for the whole CACHE_S
        try:
            from ui import makrosit
            return makrosit.CACHE_S
        except Exception:  # noqa: BLE001
            return 180
    return TG_CACHE_S if re.match(r"(/hr)?/telegram(/|-channels$|-kanali$)", path) else CACHE_S


def _rebuild(path, fn, ev):
    """A stale sitemap / robots.txt rebuilt in the background (no gate: never refused); the old copy stays on error."""
    try:
        body = fn()
        if body:
            _keep(path, time.time(), 200, body.encode("utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"javna stranica {path} nije osvježena: {type(e).__name__}: {e}"[:200], flush=True)
    finally:
        with _lock:
            _inflight.pop(path, None)
        ev.set()


def _raw(gz):
    return gzip.decompress(gz)


def _keep(path, now, code, raw):
    gz = gzip.compress(raw, 5)
    with _lock:
        _cache.pop(path, None)
        _cache[path] = (now, code, gz)
        total = sum(len(v[2]) for v in _cache.values())
        for k in [k for k in _cache if k not in KEEP_PATHS and k != path]:   # the oldest first, never the sitemap
            if total <= CACHE_MAX_MB * 1e6:
                break
            total -= len(_cache.pop(k)[2])


# ---------- the daily refresh (02:00, run_web.py daily) --------------------------------------------------------------

def drop_caches():
    """Every in-memory copy of public data in this process is dropped, so the next view of each public page is built
    from the databases as they are after the night's refresh. Called once per refresh by the marker watch
    (ui/sitelog.watch -> ui/landing.refreshed), never from a request. Returns how many rendered pages were dropped.
    The copies: rendered public pages (CACHE_S), the market snapshot (ui/marketpub, 30 min), the median account
    (ui/kolstats, 1 h) and the group-call numbers of the landing page (ourtoken/advisor, 1 h)."""
    with _lock:
        n = len(_cache)
        _cache.clear()
    for what, drop in (("tržište", _drop_market), ("medijan računa", _drop_baseline), ("grupni pozivi", _drop_advisor),
                       ("zajedničke kopije", _drop_shared)):
        try:
            drop()
        except Exception as e:  # noqa: BLE001 - that copy then simply lives out its own cache time
            print(f"javne stranice: kopija '{what}' nije odbačena: {type(e).__name__}: {e}", flush=True)
    return n


def _drop_shared():
    from ui import javniteret   # 23.11.: the influencer rows, the Telegram list, the macro view
    javniteret.forget()


def _drop_market():
    from ui import marketpub
    with marketpub._lock:
        marketpub._cache["t"] = 0.0     # the numbers stay as the fallback if the rebuild fails (marketpub.snapshot)


def _drop_baseline():
    from ui import kolstats
    kolstats._BASE.clear()


def _drop_advisor():
    from ourtoken import advisor
    advisor._CACHE.clear()


def hub_paths():
    """The public tables people land on (both languages) and the sitemap: what warm() rebuilds after the refresh."""
    return [row[0] for lang in ("en", "hr") for row in SECTIONS[lang]] + ["/sitemap.xml"]


def warm(paths=None, pause_s=1.0):
    """Build the main public tables once after the night's refresh, one after another with a pause, so the first
    visitor of the morning does not wait for them. Runs in the marker watch's thread. Returns how many were built."""
    n = 0
    for p in hub_paths() if paths is None else paths:
        try:
            if route(p):
                n += 1
        except Exception as e:  # noqa: BLE001
            print(f"javne stranice: {p} nije pripremljena: {type(e).__name__}: {e}", flush=True)
        if pause_s:
            time.sleep(pause_s)
    return n


# ---------- top Solana meme coins ----------------------------------------------------------------------------------

C = {
    "en": dict(
        lb_title="Top 100 Solana meme coins by market cap (live) | MemeSonar",
        lb_desc="The biggest Solana meme coins ranked by market cap: price, 24h change, holders, liquidity and volume, "
                "with an analysis page for every coin. Updated every few hours.",
        lb_h1="Top Solana meme coins by market cap",
        lb_lead="The {n} largest Solana meme coins with real liquidity and holders, ranked by market cap. Click a coin "
                "for its chart, safety check and which influencers called it.",
        cols=("#", "Coin", "Price", "24h", "Market cap", "Liquidity", "Holders", "24h volume"),
        updated="Updated", p_title="{sym} price, market cap & holders: is {name} safe? | MemeSonar",
        p_desc="{name} ({sym}) is the #{rank} Solana meme coin with a ${mcap} market cap and {holders} holders. Price "
               "chart, safety check, liquidity and the influencers who called it.",
        p_h1="{name} ({sym})", p_sub="price, holders and influencer calls",
        summary="{name} is the #{rank} Solana meme coin by market cap.",
        cards=("Price", "Market cap", "24h change", "Holders", "Liquidity (all pools)", "24h volume"),
        chart_p="Price", chart_h="Holders", chart_src_d="daily, last {n} days", chart_src_h="since we started tracking", chart_src_24="last 24 hours",
        safe_h="Safety check", safe=("Mint authority", "Freeze authority", "Top holders own", "Dev wallet holds",
                                     "Organic trading score", "Top 10 wallets (our data)", "Listed on exchanges"),
        yes_off="revoked ✓", no_on="active ⚠", auth_conf="sources disagree ⚠", calls_h="Influencer calls",
        calls_note="Calls older than 24 hours and what the price did after them.",
        ccols=("Date", "Influencer", "Market cap at call", "1 h", "24 h", "24h peak"), no_calls="No influencer calls "
        "measured for this coin yet.", lock_h="What members see on top",
        lock=("MemeSonar score and odds of a jump, updated every 2 minutes", "Smart-money wallets buying or selling now",
              "{n} influencer calls from the last 24 hours, live",
              "Live influencer calls from the last 24 hours", "Copy trading and alerts on the next move"),
        similar="Similar coins", addr="Contract address", copy="Copy", faq_h="Questions about {sym}",
        faq=[("What is the {sym} contract address?", "The Solana contract address of {name} is {mint}."),
             ("How many holders does {sym} have?", "{name} has {holders} holders right now."),
             ("Is {sym} safe?", "{safe} This is not financial advice; meme coins are very risky.")],
        safe_ok="Mint and freeze authority are revoked, so no one can print new tokens or freeze wallets.",
        safe_bad="Mint or freeze authority is still active, which is a risk.",
        safe_conf="Our two sources disagree on whether the mint or freeze authority is revoked, so we do not count it "
                  "as a pass.",
        safe_unk="We do not have a reading of both the mint and the freeze authority for this coin yet.", back="← Top Solana meme coins",
        lb_path="/solana-meme-coins", prof="/coin/"),
    "hr": dict(
        lb_title="Top 100 Solana meme coina po tržišnoj vrijednosti (uživo) | MemeSonar",
        lb_desc="Najveći Solana meme coini po tržišnoj vrijednosti: cijena, promjena u 24 h, holderi, likvidnost i "
                "volumen, uz stranicu s analizom za svaki coin. Osvježava se svakih par sati.",
        lb_h1="Najveći Solana meme coini po tržišnoj vrijednosti",
        lb_lead="{n} najvećih Solana meme coina s pravom likvidnošću i holderima, poredano po tržišnoj vrijednosti. "
                "Klikni coin za graf, sigurnosnu provjeru i koji su ga influenceri zvali.",
        cols=("#", "Coin", "Cijena", "24 h", "Tržišna vrij.", "Likvidnost", "Holderi", "Volumen 24 h"),
        updated="Osvježeno", p_title="{sym} cijena, market cap i holderi: je li {name} siguran? | MemeSonar",
        p_desc="{name} ({sym}) je #{rank} Solana meme coin s tržišnom vrijednošću ${mcap} i {holders} holdera. Graf "
               "cijene, sigurnosna provjera, likvidnost i influenceri koji su ga zvali.",
        p_h1="{name} ({sym})", p_sub="cijena, holderi i pozivi influencera",
        summary="{name} je #{rank} Solana meme coin po tržišnoj vrijednosti.",
        cards=("Cijena", "Tržišna vrijednost", "Promjena 24 h", "Holderi", "Likvidnost (svi poolovi)", "Volumen 24 h"),
        chart_p="Cijena", chart_h="Holderi", chart_src_d="dnevno, zadnjih {n} dana", chart_src_h="otkad ga pratimo", chart_src_24="zadnja 24 sata",
        safe_h="Sigurnosna provjera", safe=("Mint ovlast", "Freeze ovlast", "Najveći holderi drže", "Dev novčanik drži",
                                            "Organsko trgovanje", "Top 10 novčanika (naši podaci)", "Na burzama"),
        yes_off="ukinuta ✓", no_on="aktivna ⚠", auth_conf="izvori se ne slažu ⚠", calls_h="Pozivi influencera",
        calls_note="Pozivi stariji od 24 sata i što je cijena napravila nakon njih.",
        ccols=("Datum", "Influencer", "Vrijednost kod poziva", "1 h", "24 h", "Vrh 24 h"), no_calls="Još nema "
        "izmjerenih poziva influencera za ovaj coin.", lock_h="Što članovi vide uz to",
        lock=("MemeSonar ocjena i šansa za skok, osvježava se svake 2 minute", "Pametni novčanici koji upravo kupuju ili prodaju",
              "{n} poziva influencera iz zadnja 24 sata, uživo",
              "Pozivi influencera iz zadnja 24 sata, uživo", "Copy trading i obavijest o sljedećem pomaku"),
        similar="Slični coini", addr="Adresa ugovora", copy="Kopiraj", faq_h="Pitanja o {sym}",
        faq=[("Koja je adresa ugovora za {sym}?", "Solana adresa ugovora za {name} je {mint}."),
             ("Koliko holdera ima {sym}?", "{name} trenutno ima {holders} holdera."),
             ("Je li {sym} siguran?", "{safe} Ovo nije financijski savjet; meme coini su vrlo rizični.")],
        safe_ok="Mint i freeze ovlast su ukinute, pa nitko ne može tiskati nove tokene ni zamrznuti novčanike.",
        safe_bad="Mint ili freeze ovlast je još aktivna, što je rizik.",
        safe_conf="Naša dva izvora ne slažu se je li mint ili freeze ovlast ukinuta, pa to ne brojimo kao prolaz.",
        safe_unk="Za ovaj coin još nemamo očitanje obiju ovlasti, mint i freeze.", back="← Najveći Solana meme coini",
        lb_path="/hr/solana-meme-coini", prof="/hr/coin/"),
}


def _hist_or_day(hist, key, day, t):
    """Our own snapshots once they cover 2+ days, else the last 24 h rebuilt from the window changes."""
    pts = [(h["ts"], h[key]) for h in hist if h[key] is not None]
    if len(pts) >= 6 and pts[-1][0] - pts[0][0] >= 2 * 86400:
        return pts, t["chart_src_h"]
    return (day, t["chart_src_24"]) if day else (pts, t["chart_src_h"])


def _price(p, lang="en"):
    if not p:
        return "–"
    if p >= 1:
        return _loc(f"${p:,.2f}", lang)
    if p >= 0.01:
        return _loc(f"${p:.4f}", lang)
    dec = min(14, 3 - math.floor(math.log10(p)))      # 4 significant digits: $0.007281, $0.00001234
    return _loc(f"${p:.{dec}f}", lang)


def _chg(x, lang="en"):
    """Jupiter gives percent (e.g. -0.45 = -0.45%)."""
    if x is None:
        return "–"
    return f"<span class={'pos' if x > 0 else 'neg' if x < 0 else 'mut'}>{_loc(f'{x:+.1f}', lang)}%</span>"


def _icon(u, sym, mint="", size=24):
    """A coin's icon. 15.11. (vlasnik: "slike se ne učitavaju"): with the mint, from our own address (ui/tokenicons:
    fetched once on the server, small, cached, the initials when there is none); the outside link only without one."""
    style = "border-radius:50%;display:inline-block;vertical-align:middle;margin-right:8px;background:#eef"
    from ui import tokenicons
    own = tokenicons.img(mint, size, style)
    if own:
        return own
    if u and str(u).startswith("https://"):
        return (f"<img src=\"{esc(u)}\" alt=\"\" width={size} height={size} loading=lazy referrerpolicy=no-referrer "
                f"onerror=\"this.style.visibility='hidden'\" style='{style}'>")
    return ""


# 3.12. (SEO, "Crawled - currently not indexed"): the list page gets what only our data can give: a filterable table
# with the rug check per coin, charts of the top 100, a "what the data shows today" paragraph and a FAQ.
LBX = {
    "en": dict(
        today_h="What the top 100 shows today", rug_col="Rug check",
        today="Of the {n} Solana meme coins in our list, <b>{up}</b> rose and <b>{down}</b> fell in the last 24 hours; "
              "the median move was <b>{med}</b>. Together they are worth <b>{tot}</b>, and the ten largest hold "
              "<b>{top10}</b> of that. <b>{rug}</b> of {nr} passed at least 7 of our 9 "
              "<a href=/rug-check>rug checks</a> (or the same share of the checks we could run).",
        search="Search a coin by name or symbol", count="{n} of {t} coins match",
        f_mc="Market cap", f_ch="24 h", f_rug="Rug check", all="All", rising="Rising", falling="Falling",
        f_rg="Range", rg_in="In a range now",
        big10="+10% or more", rug7="7+ of 9 passed", rugl="Under 7",
        empty="No coin matches these filters.",
        bands_h="How big are the top 100?", bands_s="Number of coins per market cap band.",
        chg_h="24 h price change, top 100", chg_s="Number of coins per band of the 24 h price change.",
        stack_h="Share of the top 100's total market cap", stack_s="The ten largest coins and all the others.",
        other="Other {n} coins", rug_h="Rug check results, top 100",
        rug_s="Number of coins by how many of our 9 on-chain checks they pass. <a href=/rug-check>All rug checks →</a>",
        faq_h="Questions about Solana meme coins",
        q_big="What is the biggest Solana meme coin right now?",
        a_big="{name} ({sym}) with a market cap of {mcap}, followed by {n2} and {n3}. The list is ranked by market cap "
              "and refreshed every few hours.",
        q_in="Which coins are in this list?",
        a_in="Verified Solana tokens tagged as meme coins that really trade: enough liquidity, holders, market "
             "value and daily volume. Thin pools, where liquidity is tiny next to the market cap, are left "
             "out, because their price is easy to fake.",
        q_rug="How many top Solana meme coins pass a rug check?",
        a_rug="{rug} of the {nr} coins we could check pass at least 7 of 9 on-chain checks, or the same share of the checks we could run (mint and freeze authority, "
              "top holders, developer share, liquidity, holders, age and organic trading). See the "
              "<a href=/rug-check>rug check for every coin</a>.",
        q_upd="How often is the list updated?",
        a_upd="Prices, market caps and holders are refreshed automatically every few hours. Last update: {when}.",
        q_safe="Does a coin in the top 100 mean it is safe?",
        a_safe="No. Size and passed checks lower some risks, but meme coins can still lose most of their value. "
               "This is data, not financial advice.",
        links_h="Keep exploring", l_rug="Rug check for the top 100", l_season="Meme coin season index",
        l_infl="Check an influencer for free", l_price="Pricing",
    ),
    "hr": dict(
        today_h="Što top 100 pokazuje danas", rug_col="Provjera ruga",
        today="Od {n} Solana meme coina na našoj listi, <b>{up}</b> ih je u zadnja 24 sata poraslo, a <b>{down}</b> "
              "palo; medijan promjene je <b>{med}</b>. Zajedno vrijede <b>{tot}</b>, a deset najvećih drži "
              "<b>{top10}</b> toga. <b>{rug}</b> od {nr} prošlo je barem 7 od naših 9 "
              "<a href=/hr/provjera>provjera ruga</a> (ili isti udio provjera koje smo mogli napraviti).",
        search="Traži coin po imenu ili simbolu", count="Odgovara {n} od {t} coina",
        f_mc="Market cap", f_ch="24 h", f_rug="Provjera ruga", all="Svi", rising="Rastu", falling="Padaju",
        f_rg="Raspon", rg_in="U rasponu sada",
        big10="+10 % ili više", rug7="Prošlo 7+ od 9", rugl="Ispod 7",
        empty="Nijedan coin ne odgovara ovim filtrima.",
        bands_h="Koliko su veliki coini iz top 100?", bands_s="Broj coina po razredu tržišne vrijednosti.",
        chg_h="Promjena cijene u 24 h, top 100", chg_s="Broj coina po razredu promjene cijene u 24 sata.",
        stack_h="Udio u ukupnoj tržišnoj vrijednosti top 100", stack_s="Deset najvećih coina i svi ostali.",
        other="Ostalih {n} coina", rug_h="Rezultati provjere ruga, top 100",
        rug_s="Broj coina prema tome koliko od naših 9 provjera na blockchainu prolaze. "
              "<a href=/hr/provjera>Sve provjere ruga →</a>",
        faq_h="Pitanja o Solana meme coinima",
        q_big="Koji je trenutno najveći Solana meme coin?",
        a_big="{name} ({sym}) s tržišnom vrijednošću od {mcap}, a slijede {n2} i {n3}. Lista je poredana po tržišnoj "
              "vrijednosti i osvježava se svakih par sati.",
        q_in="Koji su coini na ovoj listi?",
        a_in="Provjereni Solana tokeni označeni kao meme coini kojima se stvarno trguje: dovoljno likvidnosti, "
             "holdera, tržišne vrijednosti i dnevnog volumena. Tanki bazeni, u kojima je likvidnost sitna prema tržišnoj "
             "vrijednosti, ne ulaze, jer im je cijenu lako lažirati.",
        q_rug="Koliko najvećih Solana meme coina prolazi provjeru ruga?",
        a_rug="{rug} od {nr} coina koje smo mogli provjeriti prolazi barem 7 od 9 provjera na blockchainu, ili isti udio provjera koje smo mogli napraviti (mint i freeze "
              "ovlast, najveći holderi, udio developera, likvidnost, holderi, starost i organsko trgovanje). Vidi "
              "<a href=/hr/provjera>provjeru ruga za svaki coin</a>.",
        q_upd="Koliko se često lista osvježava?",
        a_upd="Cijene, tržišne vrijednosti i holderi osvježavaju se automatski svakih par sati. Zadnje osvježavanje: {when}.",
        q_safe="Znači li mjesto u top 100 da je coin siguran?",
        a_safe="Ne. Veličina i prođene provjere smanjuju neke rizike, ali meme coin i dalje može izgubiti većinu "
               "vrijednosti. Ovo su podaci, a ne financijski savjet.",
        links_h="Istraži dalje", l_rug="Provjera ruga za top 100", l_season="Indeks sezone meme coina",
        l_infl="Besplatno provjeri influencera", l_price="Cijene",
    ),
}
MC_BANDS = ((0, 1e6, "<$1M"), (1e6, 1e7, "$1M–10M"), (1e7, 1e8, "$10M–100M"), (1e8, 1e9, "$100M–1B"), (1e9, None, "$1B+"))
CHG_BINS = ((None, -20, "≤ −20%"), (-20, -10, "−20…−10"), (-10, -5, "−10…−5"), (-5, 0, "−5…0"), (0, 5, "0…+5"),
            (5, 10, "+5…+10"), (10, 20, "+10…+20"), (20, None, "≥ +20%"))
HUB_CSS = (".mfaq details{border-bottom:1px solid var(--line);padding:12px 0}.mfaq summary{cursor:pointer;font-weight:650}"
           ".mfaq p{color:var(--mut);margin:8px 0 0;max-width:760px}.mfaq a,.hztoday a,.hzv .ms a{color:var(--acc);"
           "font-weight:600}")


def _band(x, lo, hi):
    return x is not None and (lo is None or x >= lo) and (hi is None or x < hi)


def _trim(bars):
    """Drop empty bands at both ends (an empty band in the middle stays: it is information)."""
    while bars and not bars[0][1]:
        bars = bars[1:]
    while bars and not bars[-1][1]:
        bars = bars[:-1]
    return bars


def faq_html(h, qa):
    if not qa:
        return ""
    return (f"<h2 class=s>{esc(h)}</h2><div class=mfaq>"
            + "".join(f"<details><summary>{esc(q)}</summary><p>{a}</p></details>" for q, a in qa) + "</div>")


def hub_links(lang, skip=""):
    """Chips between the three data hubs, the free influencer check and the prices (3.12., SEO)."""
    en = lang == "en"
    items = [("rug", "/rug-check" if en else "/hr/provjera", "Rug check for the top 100" if en else "Provjera ruga za top 100"),
             ("coins", "/solana-meme-coins" if en else "/hr/solana-meme-coini",
              "Top 100 Solana meme coins" if en else "Top 100 Solana meme coina"),
             ("season", "/meme-coin-season-index" if en else "/hr/indeks-sezone-meme-coina",
              "Meme coin season index" if en else "Indeks sezone meme coina"),
             ("check", "/check-influencer" if en else "/hr/provjeri-influencera",
              "Check an influencer for free" if en else "Besplatno provjeri influencera"),
             ("pricing", "/pricing" if en else "/hr/cijene", "Pricing" if en else "Cijene")]
    return (f"<h2 class=s>{'Keep exploring' if en else 'Istraži dalje'}</h2><div class=chips>"
            + "".join(f"<a href={h}>{esc(lab)}</a>" for k, h, lab in items if k != skip) + "</div>")


def _rug_of(r):
    from ui import coinseo
    try:
        r["a"] = json.loads(r.get("audit") or "{}")
        ok, n = coinseo.score(r)
    except (ValueError, TypeError, KeyError):
        return None
    return (ok, n) if n else None


def _top_n(d, n):
    """7.12.: "top 100" said only when the list holds 100 coins; otherwise the real count (same URL, text only)."""
    if not n or n == 100:
        return d
    return {k: (v.replace("Top 100", f"Top {n}").replace("top 100", f"top {n}") if isinstance(v, str) else v)
            for k, v in d.items()}


def coin_list_parts(rows, lang):
    """(today paragraph, charts html, faq [(q, a)]) for the top list, all from the stored rows; empty parts are ""."""
    from ui import coinseo, hubviz as V
    x, t = _top_n(LBX[lang], len(rows)), C[lang]
    rug = [r["_rug"] for r in rows if r.get("_rug")]
    chg = [r["chg24h"] for r in rows if r.get("chg24h") is not None]
    tot = sum(r["mcap"] or 0 for r in rows)
    top10 = sum(r["mcap"] or 0 for r in rows[:10])
    today = ""
    if chg and tot and rug:
        today = x["today"].format(n=len(rows), up=sum(1 for c in chg if c > 0), down=sum(1 for c in chg if c < 0),
                                  med=_loc(f"{V.median(chg):+.1f}%", lang), tot=_usd(tot, lang),
                                  top10=_loc(f"{100 * top10 / tot:.0f}%", lang),
                                  rug=sum(1 for ok, n in rug if coinseo.passes7(ok, n)), nr=len(rug))
    charts = []
    bands = _trim([(_loc(lab, lang), sum(1 for r in rows if _band(r["mcap"], lo, hi)), V.ACC) for lo, hi, lab in MC_BANDS])
    charts.append(V.columns(x["bands_h"], x["bands_s"], bands))
    cb = _trim([(_loc(lab, lang), sum(1 for c in chg if _band(c, lo, hi)), V.DOWN if hi is not None and hi <= 0 else V.UP)
                for lo, hi, lab in CHG_BINS])
    charts.append(V.columns(x["chg_h"], x["chg_s"], cb))
    if rug:
        rb = coinseo.rug_bars(rug, V.UP, "#d97706", V.DOWN)   # 7.12.: each coin's own ok/n, never k of the max n
        charts.append(V.columns(x["rug_h"], x["rug_s"], rb))
    if tot and len(rows) > 10:
        parts = []
        for i, r in enumerate(rows[:10]):
            sh = (r["mcap"] or 0) / tot
            parts.append((f"<a href={t['prof']}{r['slug']}>{esc(r['symbol'] or r['slug'])}</a> {_loc(f'{100 * sh:.1f}%', lang)}",
                          sh, V.PALETTE[i % len(V.PALETTE)], f"{r['symbol']}: {_usd(r['mcap'], lang)}"))
        rest = (tot - top10) / tot
        oth = x["other"].format(n=len(rows) - 10)
        parts.append((f"{esc(oth)} {_loc(f'{100 * rest:.1f}%', lang)}", rest, V.MUTED, oth))
        charts.append(V.stack(x["stack_h"], x["stack_s"], parts))
    charts = [c for c in charts if c]
    grid = "".join(f"<div class=hzg>{''.join(charts[i:i + 2])}</div>" for i in range(0, len(charts), 2))
    faq = []
    if len(rows) >= 3:
        r1, r2, r3 = rows[:3]
        faq.append((x["q_big"], x["a_big"].format(name=esc(r1["name"] or r1["symbol"]), sym=esc(r1["symbol"]),
                                                  mcap=_usd(r1["mcap"], lang), n2=esc(r2["name"] or r2["symbol"]),
                                                  n3=esc(r3["name"] or r3["symbol"]))))
    faq.append((x["q_in"], x["a_in"]))
    if rug:
        faq.append((x["q_rug"], x["a_rug"].format(rug=sum(1 for ok, n in rug if coinseo.passes7(ok, n)), nr=len(rug))))
    upd = max((r["updated"] or 0 for r in rows), default=0)
    if upd:
        faq.append((x["q_upd"], x["a_upd"].format(when=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(upd)))))
    faq.append((x["q_safe"], x["a_safe"]))
    return today, grid, faq


def coin_list(lang):
    from ui import coins as K, coinseo, hubviz as V
    rows = K.shown()   # 8.12. (presjek-1): the gate's set, ranked 1..n after the filter (no gaps, hubs agree)
    t, base_t, x = _top_n(C[lang], len(rows)), L[lang], _top_n(LBX[lang], len(rows))
    rug_u = coinseo.T[lang]["rug"]
    # 14.12. (val 2, spoji-tokeni): the filter group "Range" (which coins are in a declared range now), only while the
    # owner's switch is on (coinseo.filtri_on, default off) and the range data is fresh. Off: nothing below adds a
    # byte and the range is not even read.
    rg = coinseo.u_rasponu_mints() if coinseo.filtri_on() else None
    trs = []
    for r in rows:
        r["_rug"] = _rug_of(r)
        ok, n = r["_rug"] or (None, 0)
        q = esc(" ".join(str(v or "") for v in (r["name"], r["symbol"], r["slug"])).lower())
        attrs = (f' data-q="{q}"' + (f" data-mc={r['mcap']:.0f}" if r["mcap"] else "")
                 + (f" data-c={r['chg24h']:.2f}" if r["chg24h"] is not None else "") + (f" data-r={coinseo.of9(ok, n)}" if n else "")
                 + (" data-g=1" if rg and r.get("mint") in rg else ""))
        rugc = f"<a href={rug_u.format(s=r['slug'])}>{ok}/{n}</a>" if n else ""
        # 9.12. (zapis/): only the fully diluted value is known: shown with its FDV mark, as on the hubs, never as a
        # market cap and never as a dash where the coin page shows a value
        fdv = coinseo._fdv_only(r)
        mc = coinseo._mc(r, lang) if fdv else _usd(r['mcap'], lang)
        trs.append(f"<tr{attrs}><td class=mut>{r['rank']}</td><td><a href=\"{t['prof']}{r['slug']}\">{_icon(r['icon'], r['symbol'], r.get('mint'))}"
                   f"{esc(r['name'] or r['symbol'])}</a> <span class=mut>{esc(r['symbol'])}</span>"
                   f"<div class='m mut'>{mc if fdv else t['cols'][4] + ' ' + mc}</div></td>"
                   f"<td class=n>{_price(r['price'], lang)}</td><td class=n>{_chg(r['chg24h'], lang)}</td>"
                   f"<td class=n>{rugc}</td>"
                   f"<td class='n x'>{mc}</td><td class='n x'>{_usd(r['liq'], lang)}</td>"
                   f"<td class='n x'>{_int(r['holders'], lang)}</td><td class='n x'>{_usd(r['vol24'], lang)}</td></tr>")
    cols = tuple(t["cols"][:4]) + (x["rug_col"],) + tuple(t["cols"][4:])
    head = "".join(f"<th class='{'n' if j > 1 else ''}{' x' if j > 4 else ''}'>{c}</th>" for j, c in enumerate(cols))
    upd = max((r["updated"] or 0 for r in rows), default=0)
    when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(upd)) if upd else ""
    rg_group = [(x["f_rg"], [(x["all"], ""), (x["rg_in"], "g:1:")])] if rg is not None else []
    fbar = V.filter_bar("lbt", x["search"], rg_group + [
        (x["f_mc"], [(x["all"], ""), ("$1B+", "mc:1e9:"), (_loc("$100M–1B", lang), "mc:1e8:1e9"),
                     (_loc("$10M–100M", lang), "mc:1e7:1e8"), ("< $10M", "mc::1e7")]),
        (x["f_ch"], [(x["all"], ""), (x["rising"], "c:0.0001:"), (x["falling"], "c::0"), (x["big10"], "c:10:")]),
        (x["f_rug"], [(x["all"], ""), (x["rug7"], "r:7:"), (x["rugl"], "r::7")])], x["count"])
    table = (f"{fbar}<div class=tw><table class=coins id=lbt><thead><tr>{head}</tr></thead><tbody>{''.join(trs)}</tbody></table>"
             f"<p id=lbt-e class=hzempty>{x['empty']}</p></div>"
             f"<p class=mut style='font-size:13px'>{t['updated']} {when} · Jupiter, MemeSonar</p>"
             if trs else f"<p class=mut>{base_t['none']}</p>")
    today, charts, faq = coin_list_parts(rows, lang) if rows else ("", "", [])
    today_box = (f"<section class=hztoday><h2>{x['today_h']}</h2><p>{today}</p>"
                 f"<p class=mut>{t['updated']} {when}</p></section>") if today else ""
    body = (f"<section class=ph1><div class=eyebrow>MemeSonar</div><h1>{t['lb_h1']}</h1>{_bnb_switch(lang)}"
            f"<p class=lead>{t['lb_lead'].format(n=len(rows) or 100)}</p></section>{today_box}{table}{charts}"
            f"<div class=lock><p>{base_t['lb_lock']}</p><a class='btn sm' href={base_t['home']}#pristup>{base_t['cta']}</a></div>"
            + faq_html(x["faq_h"], faq) + hub_links(lang, skip="coins")
            + _seo_extra(lambda S: S.list_links(lang))
            + core_links("coin", lang, skip={f"{t['prof']}{r['slug']}" for r in rows})
            + (f"<style>{V.CSS}{HUB_CSS}</style>{V.JS}" if rows else ""))
    jsonld = V.ld({
        "@context": "https://schema.org", "@type": "ItemList", "name": t["lb_h1"],
        "itemListElement": [{"@type": "ListItem", "position": r["rank"], "name": f"{r['name']} ({r['symbol']})",
                             "url": f"{os.environ.get('RENDER_EXTERNAL_URL', '').rstrip('/')}{t['prof']}{r['slug']}"}
                            for r in rows[:100]]}) + V.faq_ld(faq)
    return _shell(lang, t["lb_title"], t["lb_desc"], "/solana-meme-coins", "/hr/solana-meme-coini", body, jsonld=jsonld)


TP_CLS = {"en": {"lp": "Liquidity pools", "burn": "Burned", "exchange": "Exchanges", "team": "Team / dev",
                  "insider": "Insiders", "whale": "Whales", "normal": "Other top 20"},
          "hr": {"lp": "Bazeni likvidnosti", "burn": "Spaljeno", "exchange": "Burze", "team": "Tim / dev",
                 "insider": "Insajderi", "whale": "Kitovi", "normal": "Ostali iz top 20"}}
TP_COL = {"lp": "#94a3b8", "burn": "#64748b", "exchange": "#0891b2", "team": "#dc2626", "insider": "#ea580c",
          "whale": "#7c3aed", "normal": "#16a34a"}


def coin_page(slug, lang):
    from ui import coins as K
    if not re.fullmatch(r"[a-z0-9\-]{1,40}", slug or ""):
        return None
    r, hist = K.coin(slug)
    if not r:
        return None
    # 8.12. (zapis/, prijedlog 10): the token's stored record first, so price, market cap, liquidity, 24 h volume and
    # holders each have ONE value for everything below (ui/tokenstranica.coin_view). Without a record, or when that
    # module fails, the list row as it is: the page is then exactly as before
    r = _tp(lambda T: T.coin_view(r, lang), r)
    zv = r.get("zapis_view") or {}
    t, base_t = C[lang], L[lang]
    o = K.ours(r["mint"], PUBLIC_DELAY_S)
    from ui import bogatije as B
    snap = _tp(lambda T: T._read(mint=r["mint"])[0], None)   # 3.12.: read once, used by every section below
    sd = (snap or {}).get("data") or {}
    sd = _tp(lambda T: T.clean(sd), sd)   # 7.12. (audit): no bad candle, no "no price" marker from a stored snapshot
    name, sym = esc(r["name"] or r["symbol"]), esc(r["symbol"])
    same = name.lower().lstrip("$") == sym.lower().lstrip("$")
    a = json.loads(r["audit"] or "{}")
    hold = _int(r["holders"], lang)
    vol_txt = "$0" if zv.get("vol0") else _usd(r["vol24"], lang)    # a measured zero is "$0", not "we do not know"
    liq_txt = "$0" if zv.get("liq0") else _usd(r["liq"], lang)
    # 9.12. (proposal 6): the lead no longer repeats the numbers; each is printed once, in its card
    summary = t["summary"].format(name=name, rank=r["rank"] or "–")
    c24 = r["chg24h"]
    chg_card = (f"<b class={'pos' if c24 > 0 else 'neg'}>{_loc(f'{c24:+.1f}', lang)}%</b>" if c24 is not None else "<b>–</b>")
    labs = [zv.get("labels", {}).get(i, lab) for i, lab in enumerate(t["cards"])]   # a card is named by what it shows
    card = [f"<div class=card>{v if v.startswith('<b') else f'<b>{v}</b>'}<span>{lab}</span></div>"
            for v, lab in zip((_price(r["price"], lang), zv.get("fdv_txt") or _usd(r["mcap"], lang), chg_card,
                               hold, liq_txt, vol_txt), labs)]
    # 9.12. (proposal 6): the first screen has the price, its 24 h change and the market cap, liquidity and volume once
    # each; the holder count is the first card inside "More"
    cards, hold_card = "".join(card[:3] + card[4:]), card[3]
    # 7.12. (audit coin-10): ONE holder count on the page, Jupiter's (the card, the rug check, the FAQ). The chart and
    # the trend sentence read the same count from our snapshots of the list, never the other daily count (dugo.db)
    # 8.12. (zapis/): when the page's count is not Jupiter's (the record's own count), Jupiter's history is not drawn
    jup_count = zv.get("hold_kind", "jup") == "jup"
    # 3.12. (SEO): the price / market cap history with range toggles and tooltips, from our daily closes
    # 7.12. (audit): the token-page snapshot's daily closes first, the same series its "Change 7 / 30 / 90 days" row
    # reads, so the 30-day sentence, the chart and the statistics never disagree; our own candles without a snapshot
    # 7.12. (audit coin-9): never a series that ended days ago under today's price cards. A frozen snapshot's closes
    # are not used at all; of the others the first one that reaches the last STALE_DAYS wins (the snapshot's, our
    # daily candles, the list's own price snapshots by day). Nothing current: no interactive chart on a frozen page.
    spx = [tuple(x) for x in (sd.get("hist") or {}).get("px") or []]
    frozen = bool(snap) and not snap.get("active")
    own = [(c["day"], c["c"]) for c in o["candles"] if c["c"]]
    byday = {}
    for h in hist:
        if h["price"]:
            byday[h["ts"] // 86400 * 86400] = h["price"]
    own, byday = (_tp(lambda T: T.closes(x, r["price"]), x) for x in (own, sorted(byday.items())))
    now_ts = time.time()

    def current(pts):
        return len(pts) >= 2 and now_ts - pts[-1][0] <= B.STALE_DAYS * 86400
    pxs = next((x for x in (([] if frozen else [spx]) + [own, byday]) if current(x)), None)
    if pxs is None:
        pxs = [] if frozen else (spx if len(spx) >= 2 else own if len(own) >= 2 else spx)
    # 9.12. (proposal 6): the ONE chart (ui/graf.py through ui/bogatije.chart): the daily closes above, the snapshot's
    # daily volume when the closes are the snapshot's, the range band(s) and the markers (first call of each account,
    # the number of tracked wallets that bought on a day, both older than PUBLIC_DELAY_S). The static price and holder
    # charts without axes are gone; the holder count is a card inside "More".
    znote = _tp(lambda T: T.zdravlje_nota(r["mint"], lang))   # 23.12.: what we saw; no verdict line and no range beside it
    rsp = {} if znote else _tp(lambda T: T.raspon_info(r["mint"], lang), {}) or {}
    sd_calls = [c for c in (sd.get("calls") or {}).get("list") or [] if c.get("clean", 1) and c.get("who")
                and not BAD.search(c["who"])]
    mk_calls = sd_calls if snap else [{"ts": c["ts"], "who": (c["handle"] or "")[3:] if (c["handle"] or "").startswith("tg:")
                                       else c["handle"], "kind": "tg" if (c["handle"] or "").startswith("tg:") else "x"}
                                      for c in o["calls"] if c.get("handle")]
    # 21.12. (provjera): with the owner's switch on, the snapshot's clean calls carry what happened after the post;
    # the fallback rows (no snapshot, not filtered) never do. Only on a page that gets the block "How this token
    # started" (`extra` below, the same two conditions), so the switch changes exactly the pages of the owner's list
    rez = bool(_tp(lambda T: bool(snap and snap.get("data")) and T.pocetak_html(r["mint"], lang), False))
    marks = sorted(_tp(lambda T: T.oznake_poziva(mk_calls, now_ts, PUBLIC_DELAY_S, rezultat=rez, lang=lang), [])
                   + _tp(lambda T: T.oznake_kupnji(r["mint"], delay_s=PUBLIC_DELAY_S), []), key=lambda x: x[0])
    # 14.12. (credit): the closes are stored GeckoTerminal daily candles when they are the snapshot's and it carries
    # daily volume (only the candle tables bring volume) or our dugo.db candles; the list's own price snapshots are not
    gt = (pxs is spx and bool((sd.get("hist") or {}).get("vol"))) or (pxs is own and bool(own))
    ichart = B.chart("c", _sym(r["symbol"], r["mint"]),
                     {"px": pxs, "vol": [tuple(x) for x in (sd.get("hist") or {}).get("vol") or []] if pxs is spx else [],
                      "band": rsp.get("band"), "marks": marks, "gt": gt,
                      "note_calls": _tp(lambda T: T.nota_poziva(marks, lang)) if rez else ""}, lang)
    charts = ichart
    # 7.12. (audit coin-7): ONE answer per authority for the rug check, this table, the FAQ and the risk line: Jupiter's
    # live flag and the snapshot's RugCheck reading together; when they disagree the page says so and counts no pass
    def _jf(k):
        return None if a.get(k) is None else ("off" if a.get(k) else "on")
    auth = _tp(lambda T: T.coin_auth(a, sd), None) or {"mint": _jf("mintAuthorityDisabled"),
                                                       "freeze": _jf("freezeAuthorityDisabled")}
    aw = {"off": t["yes_off"], "on": t["no_on"], "conflict": t["auth_conf"], None: "–"}
    # (coin-10): the second top-10 share ("our data", another definition than the rug check's) is no longer printed
    sv = [aw[auth.get("mint")], aw[auth.get("freeze")],
          f"{a['topHoldersPercentage']:.0f}%" if a.get("topHoldersPercentage") is not None else "–",
          f"{a['devBalancePercentage']:.1f}%" if a.get("devBalancePercentage") is not None else "–",
          f"{r['organic']:.0f}/100" if r["organic"] is not None else "–", "–",
          (f"{o['cex'][0]}" + _seo_extra(lambda S: S.cex_short(o["cex"][1]))) if o["cex"] and o["cex"][0] else "–"]
    safe = ("<div class=tw><table><tbody>" + "".join(f"<tr><td>{k}</td><td class=n><b>{v}</b></td></tr>"
                                                    for k, v in zip(t["safe"], sv) if v != "–") + "</tbody></table></div>")
    if o["cex"] and o["cex"][0]:   # 14.12. (credit): the exchange count and names are CoinGecko's (dugo.db listings)
        try:
            from ui import longtailpub
            safe += longtailpub.credit(lang)
        except Exception:  # noqa: BLE001 - the coin page never breaks for an extra
            pass
    crow = []
    known = known_handles()   # 14.12. (dead links): a link only to an influencer page that exists (profile()'s rows)
    for c in o["calls"]:
        h = c["handle"] or ""
        hk = known.get(h.lower())
        who = (f"<a href=\"{base_t['prof']}{esc(hk)}\">@{esc(h)}</a>" if hk else
               f"@{esc(h)}" if HANDLE.fullmatch(h) else esc(h))
        crow.append(f"<tr><td class=mut>{time.strftime('%Y-%m-%d', time.gmtime(c['ts']))}</td><td>{who}</td>"
                    f"<td class=n>{_usd(c['mcap0'], lang)}</td>"
                    + "".join(f"<td class='n {_cls(c[k])}'>{_pct(c[k], True)}</td>" for k in ("r1h", "r24h", "max24"))
                    + "</tr>")
    ch = "".join(f"<th{' class=n' if j > 1 else ''}>{x}</th>" for j, x in enumerate(t["ccols"]))
    calls = (f"<div class=tw><table><thead><tr>{ch}</tr></thead><tbody>{''.join(crow)}</tbody></table></div>"
             if crow else f"<p class=mut>{t['no_calls']}</p>")
    calls = _tp(lambda T: T.coin_calls(r["mint"], lang, snap)) or calls   # 15.11.: clean calls, X + Telegram
    lock = ("<div class=lock style='display:block'><b style='font-size:18px'>" + t["lock_h"] + "</b><ul class=lk>"
            + "".join(f"<li>🔒 {x.format(n=o['fresh'])}</li>" for j, x in enumerate(t["lock"])
                      if j != (3 if o["fresh"] else 2))
            + f"</ul><a class='btn sm' href={base_t['home']}#pristup>{base_t['cta']}</a></div>")
    rows = K.shown()   # 8.12. (vrata): 'similar' chips come from the same gated set as the list
    idx = next((i for i, x in enumerate(rows) if x["mint"] == r["mint"]), None)
    near = [x for x in rows[max(0, (idx or 0) - 4):(idx or 0) + 5] if x["mint"] != r["mint"]][:8] if idx is not None else []
    sim = "".join(f"<a href=\"{t['prof']}{x['slug']}\">{esc(x['symbol'])} · {_usd(x['mcap'], lang)}</a>" for x in near)
    mint = esc(r["mint"])
    links = (f"<a href=\"https://dexscreener.com/solana/{mint}\" target=_blank rel=\"nofollow noopener\">DexScreener ↗</a> · "
             f"<a href=\"https://solscan.io/token/{mint}\" target=_blank rel=\"nofollow noopener\">Solscan ↗</a>")
    addr = (f"<div class=card style='margin:18px 0'><span class=mut style='font-size:13px'>{t['addr']}</span>"
            f"<div style='display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:6px'><code style='font-size:13px;"
            f"word-break:break-all'>{mint}</code><button class='btn g sm' type=button onclick=\"navigator.clipboard&&"
            f"navigator.clipboard.writeText('{mint}');this.textContent='✓'\">{t['copy']}</button></div>"
            f"<div style='margin-top:8px;font-size:14px'>{links}</div></div>")
    av = [auth.get("mint"), auth.get("freeze")]
    safe_txt = (t["safe_bad"] if "on" in av else t["safe_conf"] if "conflict" in av else
                t["safe_ok"] if av == ["off", "off"] else t["safe_unk"])
    faq = [(q.format(sym=sym, name=name), ans.format(sym=sym, name=name, mint=mint, holders=hold, safe=safe_txt))
           for q, ans in t["faq"]]
    if znote:   # 23.12.: "is it safe" is not answered from the contract alone beside the health notice
        faq = [qa for qa, (_q, ans) in zip(faq, t["faq"]) if "{safe}" not in ans]
    # 3.12. (SEO): rug check at a glance, a summary from the coin's own numbers, the calls on a timeline, who called it,
    # generated questions (rug, who called it, the last 30 days), the date of the data and links to the tools
    try:
        checks = B.rug_checks(dict(r, a=a), lang, auth=auth)
    except Exception:  # noqa: BLE001 - the coin page never breaks for an extra
        checks = []
    hs = (sd.get("holders") or {}).get("shares") or {}
    if hs:
        segs = [(TP_CLS[lang][k], v, TP_COL[k]) for k, v in sorted(hs.items(), key=lambda kv: -kv[1]) if k in TP_CLS[lang]]
        seg_t = B.T[lang]["hold_h"]
    elif a.get("topHoldersPercentage") is not None and 0 < a["topHoldersPercentage"] <= 100:
        v = a["topHoldersPercentage"]
        segs = [(B.T[lang]["top_top"], v, "#f59e0b"), (B.T[lang]["top_rest"], 100 - v, "#16a34a")]
        seg_t = B.T[lang]["top_h"]
    else:
        segs, seg_t = [], ""
    rug = B.rug_card(checks, lang, segs, seg_t, checked_ts=r.get("updated"))
    hold_series = [(h["ts"], h["holders"]) for h in hist if h["holders"]] if jup_count else []   # the card's own count
    cst = (sd.get("calls") or {}).get("stats") or {}
    rug = _tp(lambda T: T.bez_pohvale(rug, lang), "") if znote else rug
    summary2 = B.coin_summary(sym, pxs, hold_series, cst, {"checks": [] if znote else checks}, lang)
    clist = [c for c in (sd.get("calls") or {}).get("list") or [] if c.get("clean", 1) and c.get("who")
             and not BAD.search(c["who"])]
    scat = B.scatter("c", [{"ts": c["ts"], "r24h": c.get("r24h"), "r1h": c.get("r1h"),
                            "sym": ("@" if c.get("kind") == "x" else "Telegram: ") + c["who"]} for c in clist], lang)
    cnt = {}
    for c in (clist if snap else [{"kind": "x", "who": x["handle"] or ""} for x in o["calls"]]):
        hh = known.get((c.get("who") or "").lower()) if c.get("kind") == "x" else None
        if hh:
            cnt[hh] = cnt.get(hh, 0) + 1
    callers = sorted(cnt.items(), key=lambda kv: -kv[1])[:12]
    inf_chips = B.chips(B.T[lang]["inf_h"].format(sym=sym),
                        [(f"{base_t['prof']}{hh}", B.T[lang]["inf_chip"].format(h=esc(hh), k=k)) for hh, k in callers])
    names = list(dict.fromkeys(f"@{esc(c['who'])}" if c.get("kind") == "x" else f"Telegram {esc(c['who'])}"
                               for c in clist))
    try:   # 8.12. (coin-3): "meme coins are very risky" only on a page with evidence that the coin is one
        from kvaliteta import vrata
        is_meme = vrata.je_meme(r)
    except Exception:  # noqa: BLE001
        is_meme = False
    for extra in (B.rug_qa(sym, checks if a and not znote else [], lang, meme=is_meme), B.who_qa(sym, cst, names, lang),
                  B.move_qa(sym, pxs, lang)):
        if extra:
            faq.append(extra)
    faq_html, faq_ld = B.faq(faq, t["faq_h"].format(sym=sym))
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    title = t["p_title"].format(name=r["name"] or r["symbol"], sym=r["symbol"])
    upd = r.get("updated")
    jsonld = faq_ld + (B._ld({"@context": "https://schema.org", "@type": "WebPage", "name": title,
                              "url": f"{base}{t['prof']}{slug}", "dateModified": B.iso(upd)}) if upd else "")
    rug_link = ((f"/rug-check/{slug}" if lang == "en" else f"/hr/provjera/{slug}"), B.T[lang]["rug_coin"].format(sym=sym))
    # 9.12. (proposal 6): two screens (cards, verdict with its reasons, the chart; then the Range, Wallets and Safety
    # tiles), everything else in the same HTML behind one "More"
    # the trend is measured on the chart's own closes, as its 30 d tab measures it (9.12. review: one number per screen)
    chg = {"30d": _tp(lambda T: T.promjena(pxs, 30, now_ts), None), "7d": _tp(lambda T: T.promjena(pxs, 7, now_ts), None)}
    verdict, reasons = _tp(lambda T: T.presuda(lang, rsp, chg, cst, checks, None, sd.get("m")), ("", []))
    if znote:
        znote, verdict, reasons = f"<style>{_tp(lambda T: T.CSS)}</style>" + znote, "", []
    extra = _tp(lambda T: T.coin_extra(r, lang, snap))
    rest = ((f"<p class=rq-sum>{summary2}</p>" if summary2 else "") + f"<div class=cards>{hold_card}</div>"
            + (f"<div id=rug>{rug}</div>" if rug else "") + lock
            + f"<h2 class=s>{t['safe_h']}</h2>{safe}<h2 class=s>{t['calls_h']}</h2><p class=mut>{t['calls_note']}</p>"
            f"{scat}{calls}{inf_chips}{extra}{addr}{faq_html}"
            + _seo_extra(lambda S: S.more(r, lang, ("coin", "buy", "rug") if znote else ("coin",))))
    # 14.12.: the summary names the Graduation section when the page has one (the README sends judges to #bondanje)
    grad = ("grad",) if "id=bondanje" in (extra or "") else ()
    # 21.12. (provjera): "How this token started" is in `extra` only with the owner's switch on (and a snapshot);
    # its tile and its name in the summary follow the block, never without it
    poc = ("pocetak",) if "id=pocetak>" in (extra or "") else ()
    poc_t = _tp(lambda T: T.pocetak_plocica(r["mint"], lang), ("", "")) if poc else ("", "")
    more = _tp(lambda T: T.vise_html(lang, rest, (("sum",) if summary2 else ()) + ("safety", "calls")
                                     + ((("stats",) + grad + poc + ("holders",)) if extra else ()) + ("faq",)), rest)
    body = (f"<section class=ph1><div class=crumb><a href={t['lb_path']}>{t['back']}</a></div>"
            f"<h1>{_icon(r['icon'], sym, r.get('mint'), 44)}{t['p_h1'].format(name=name, sym=sym)} "
            f"<span class=mut style='font-weight:500;font-size:.5em'>{t['p_sub']}</span></h1>"
            f"<p class=lead>{summary}</p>{B.updated(upd, lang)}</section>"
            + _tp(lambda T: T.frozen_note(snap, lang)) + znote
            + f"<div class=cards>{cards}</div>{zv.get('note') or ''}"
            + _tp(lambda T: f"<style>{T.TK_CSS}</style>" + T.presuda_html(verdict, reasons)) + charts
            + _tp(lambda T: T.plocice_html(poc_t[0], rsp.get("tile"), T.novcanici_html(r["mint"], lang, sym=r["symbol"]),
                                           T.sigurnost_html(checks, lang, oprez=bool(znote)), poc_t[1]))
            + more
            + (f"<h2 class=s>{t['similar']}</h2><div class=chips>{sim}</div>" if sim else "")
            + B.next_links(lang, None if znote else rug_link) + B.assets() + _tp(lambda T: T._graf_assets(charts)) + _tp(lambda T: T.TK_JS))
    desc = t["p_desc"].format(name=r["name"] or r["symbol"], sym=r["symbol"], rank=r["rank"] or "–",
                              mcap=_usd(r["mcap"], lang).lstrip("$"), holders=hold)
    return _shell(lang, title, desc, f"/coin/{slug}", f"/hr/coin/{slug}", body, jsonld=jsonld)


# ---------- public glossary ----------------------------------------------------------------------------------------

G_T = {
    "en": dict(title="Crypto & Solana meme coin glossary: {n} terms explained | MemeSonar",
               desc="Plain-English explanations of crypto, Solana meme coin, trading and influencer terms: market cap, "
                    "liquidity, rug pull, KOL, copy trading, DCA, slippage and more.",
               h1="Crypto glossary", lead="{n} terms from Solana meme coin trading, explained in plain words, with "
               "examples and how MemeSonar measures them.", ex="Example", rel="Related terms", all="← All terms",
               live="See it live", path="/glossary/", idx="/glossary", t_title="{q} {name} explained | MemeSonar",
               faq="Frequently asked"),
    "hr": dict(title="Kripto rječnik: {n} pojmova o Solana meme coinima objašnjeno | MemeSonar",
               desc="Jednostavna objašnjenja kripto pojmova: tržišna vrijednost, likvidnost, rug pull, KOL, copy "
                    "trading, DCA, slippage i drugo.",
               h1="Kripto rječnik", lead="{n} pojmova iz trgovanja Solana meme coinima, objašnjeno jednostavno, s "
               "primjerima i načinom na koji ih MemeSonar mjeri.", ex="Primjer", rel="Povezani pojmovi",
               all="← Svi pojmovi", live="Pogledaj uživo", path="/hr/rjecnik/", idx="/hr/rjecnik",
               t_title="{q} {name} objašnjeno | MemeSonar", faq="Česta pitanja"),
}
_HR_LIVE = {"/solana-meme-coins": "/hr/solana-meme-coini", "/influencers": "/hr/influenceri",
            "/best-crypto-tools/crypto-wallets": "/hr/najbolji-kripto-alati/kripto-novcanici",
            "/best-crypto-tools/trading-bots": "/hr/najbolji-kripto-alati/trading-botovi",
            "/best-crypto-tools/rug-checkers": "/hr/najbolji-kripto-alati/provjera-ruga",
            "/best-crypto-tools/crypto-apis": "/hr/najbolji-kripto-alati/kripto-api",
            "/best-crypto-tools/copy-trading-platforms": "/hr/najbolji-kripto-alati/copy-trading-platforme",
            "/best-crypto-tools/telegram-trading-bots": "/hr/najbolji-kripto-alati/telegram-trading-botovi"}
_HR_LABEL = {"/hr/solana-meme-coini": "najveći Solana meme coini", "/hr/influenceri": "ljestvica influencera",
             "/hr/najbolji-kripto-alati/kripto-novcanici": "usporedba kripto novčanika",
             "/hr/najbolji-kripto-alati/trading-botovi": "usporedba trading botova i naknada",
             "/hr/najbolji-kripto-alati/provjera-ruga": "usporedba alata za provjeru ruga",
             "/hr/najbolji-kripto-alati/kripto-api": "usporedba kripto API-ja",
             "/hr/najbolji-kripto-alati/copy-trading-platforme": "usporedba copy trading platformi",
             "/hr/najbolji-kripto-alati/telegram-trading-botovi": "objašnjene postavke Telegram botova"}


def _gterm(e, lang):
    """(slug, name, question, short, long, example) of one public glossary entry in a language."""
    if lang == "en":
        return e["en"], e["name"], e["q"], e["short"], e["long"], e["ex"]
    from ui import glossary_public as GP
    t = GP.hr_term(e)
    return e["hr"], t["name"], f"Što je {t['name']}?", t["short"], t["long"], t["primjer"]


def glossary_index(lang):
    from ui import glossary_public as GP
    g = G_T[lang]
    items = sorted((_gterm(e, lang) for e in GP.ENTRIES), key=lambda x: x[1].lower())
    lis = "".join(f"<a class=gi href=\"{g['path']}{s_}\"><b>{esc(n)}</b><span>{esc(sh)}</span></a>"
                  for s_, n, _q, sh, _l, _e in items)
    body = (f"<section class=ph1><div class=eyebrow>MemeSonar</div><h1>{g['h1']}</h1>"
            f"<p class=lead>{g['lead'].format(n=len(items))}</p></section><div class=gl>{lis}</div>"
            f"<div class=lock><p>{L[lang]['lb_lock']}</p><a class='btn sm' href={L[lang]['home']}#pristup>"
            f"{L[lang]['cta']}</a></div>")
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    jsonld = ('<script type="application/ld+json">' + json.dumps({
        "@context": "https://schema.org", "@type": "DefinedTermSet", "name": g["h1"], "url": base + g["idx"],
        "hasDefinedTerm": [{"@type": "DefinedTerm", "name": n, "description": sh, "url": f"{base}{g['path']}{s_}"}
                           for s_, n, _q, sh, _l, _e in items]}, ensure_ascii=False) + "</script>")
    return _shell(lang, g["title"].format(n=len(items)), g["desc"], "/glossary", "/hr/rjecnik", body, jsonld=jsonld)


def glossary_term(slug, lang):
    from ui import glossary_public as GP
    e = (GP.BY_EN if lang == "en" else GP.BY_HR).get(slug)
    if not e:
        return None
    g = G_T[lang]
    s_, name, q, short, long, ex = _gterm(e, lang)
    live = ""
    if e["live"]:
        href, label = e["live"]
        href = href if lang == "en" else _HR_LIVE.get(href, href)
        label = label if lang == "en" else _HR_LABEL.get(href, label)
        live = f"<p><a class='btn g sm' href={href}>{g['live']}: {esc(label)} →</a></p>"
    rel = "".join(f"<a href=\"{g['path']}{_gterm(r, lang)[0]}\">{esc(_gterm(r, lang)[1])}</a>" for r in GP.related(e, lang))
    body = (f"<section class=ph1><div class=crumb><a href={g['idx']}>{g['all']}</a></div><h1>{esc(q)}</h1>"
            f"<p class=lead><b style='color:var(--fg)'>{esc(name)}:</b> {esc(short)}</p></section>"
            f"<div class=gbody>" + (f"<p>{esc(long)}</p>" if long else "")
            + (f"<div class=card style='margin:18px 0'><span class=mut style='font-size:13px'>{g['ex']}</span>"
               f"<p style='margin:6px 0 0'>{esc(ex)}</p></div>" if ex else "") + live + GP.extra(e, lang) + "</div>"
            + (f"<h2 class=s>{g['rel']}</h2><div class=chips>{rel}</div>" if rel else "")
            + f"<div class=lock><p>{L[lang]['lb_lock']}</p><a class='btn sm' href={L[lang]['home']}#pristup>"
              f"{L[lang]['cta']}</a></div>")
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    answer = short + (" " + long if long else "")
    jsonld = ('<script type="application/ld+json">' + json.dumps([
        {"@context": "https://schema.org", "@type": "DefinedTerm", "name": name, "description": short,
         "url": f"{base}{g['path']}{s_}",
         "inDefinedTermSet": {"@type": "DefinedTermSet", "name": g["h1"], "url": base + g["idx"]}},
        {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": answer}}]},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [   # 23.11.
            {"@type": "ListItem", "position": 1, "name": g["h1"], "item": base + g["idx"]},
            {"@type": "ListItem", "position": 2, "name": name, "item": f"{base}{g['path']}{s_}"}]}],
        ensure_ascii=False) + "</script>")
    title = g["t_title"].format(q=q, name=name)
    if len(seo_title(title)) > 60:      # 23.11.: "What is FDV (...)? FDV (...) explained" repeats itself; the question alone
        title = q
    desc = (short + " " + long)[:155].rsplit(" ", 1)[0] + "…" if len(short + " " + long) > 155 else (short + " " + long).strip()
    return _shell(lang, title, desc, f"/glossary/{e['en']}", f"/hr/rjecnik/{e['hr']}", body, jsonld=jsonld)
