"""The "Hackathon" page for the judges of the CoinGecko x Superteam "Long Tail" hackathon (owner, 8.12.2026).

  /hackathon (EN), /hr/hackathon (HR)   one page with everything a judge needs: what the Graduation Survival Tracker
                                         is, its live numbers, how the CoinGecko API and Solana are used, how to run it,
                                         and the repository README behind a password (POST to the same address).

Data: only what the tracker already stores, read through ui/longtailpub (summary(), usage(), _ro/_q: read only, never
creates the database). No API call is made to build this page.
Indexing: noindex (meta from ui/public._shell, X-Robots-Tag "noindex, follow" from run_ui), not in the sitemap, robots.txt
untouched. Menu: one item "Hackathon" next to the tracker link (ui/sitenav PLUGINS -> nav_items); MENU below (or the
setting HACKATHON_MENU=0) takes it out after the results on 22.12.
README: shown only in the answer to a POST with the right password (setting HACKATHON_README_PASS, compared with
hmac.compare_digest). Without that setting there is no form (fail closed, no default). The typed value is never logged,
stored or echoed. At most ATTEMPTS tries per address per WINDOW_S, kept in memory.
Never shown: weights, thresholds, formulas, costs, keys, setting names, wallet addresses.
"""
import hmac
import os
import re
import threading
import time

from ui.html import esc

PATHS = {"en": "/hackathon", "hr": "/hr/hackathon"}
MENU = True   # 22.12. (results day): set to False (or HACKATHON_MENU=0 in the settings) to take the menu item out
TRACKER = {"en": "/graduation-survival", "hr": "/hr/prezivljavanje-nakon-bondanja"}
API_CARD = "/graduation-survival/api-usage"
HACKATHON_URL = "https://superteam.fun/earn/hackathon/long-tail"
REPO_URL = "https://github.com/Jurebro93/crypto-bot"
README_URL = REPO_URL + "#readme"
CODE_URL = REPO_URL + "/tree/main/longtail"
CG_API_URL = "https://www.coingecko.com/en/api"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README_PATH = os.path.join(ROOT, "README.md")

ATTEMPTS, WINDOW_S = 10, 600     # README password: tries per address per window (memory only)
WRONG_DELAY_S = 1.0              # fixed pause before a "wrong password" answer
MAX_ADDRS = 5000                 # the attempt table never grows past this many addresses
SOLANA_TTL_S = 600
_tries = {}
_tries_lock = threading.Lock()
_sol = {"t": 0.0, "db": None, "data": None}
_sol_lock = threading.Lock()


def menu_on():
    return MENU and os.environ.get("HACKATHON_MENU", "1").strip() != "0"


def nav_items(lang):
    """ui/sitenav plugin: one item "Hackathon" right after the tracker link (same word in both languages)."""
    if not menu_on():
        return []
    lang = "en" if lang == "en" else "hr"
    desc = "For the Long Tail judges" if lang == "en" else "Za suce Long Tail hackathona"
    return [("tools", PATHS[lang], "Hackathon", desc, TRACKER[lang])]


def is_page(path):
    return path in PATHS.values()


# ---------- texts -----------------------------------------------------------------------------------------------------

T = {
    "en": dict(
        title="Hackathon: Graduation Survival Tracker for the Long Tail judges",
        desc="Everything for the CoinGecko x Superteam Long Tail judges: what the tracker is, its live numbers, how the "
             "CoinGecko API and Solana are used, and how to run it.",
        h1="Graduation Survival Tracker: for the Long Tail judges",
        what=("Who it is for: a Solana trader who sees a pump.fun, letsbonk or bags token leave its bonding curve and "
              "has to decide fast whether to buy and how long to hold.",
              "The question it answers: how many of these tokens are still alive after 1 hour, 6 hours, 1 day, "
              "3 days and 1 week.",
              "How: every graduation we find is followed to day 7, dead ones included, and the result is a public "
              "page that refreshes every 10 minutes."),
        b_live="Open the live tracker", b_repo="Public GitHub repo", b_hack="Hackathon page",
        num_h="Live numbers", num_src="From the tracker's own store, computed {t}.",
        n_tracked="graduations tracked", n_since="since {a}", n_24="alive after 24 h", n_7="alive after 7 days",
        n_of="of {n} graduations from {a} to {b}",
        hz_h="Survival at each age", hz_age="Age", hz_alive="Still alive", hz_n="Still followed (n)",
        hz_note="Share of all {n} tracked graduations still alive at each age. n is how many tokens we have followed "
                "that long.",
        lp_h="By launchpad", lp="Launchpad", lp_n="Graduations (n)", small="small sample",
        new_h="Freshest graduations", tok="Token", age="Age", st="Status", alive="alive", dead="dead after {h}",
        refreshed="Data last refreshed {t}.",
        empty="Data is being collected. The numbers appear here as soon as the tracker has followed its first "
              "graduations.",
        computing="The numbers are being computed. Reload the page in a minute.",
        cg_h="How Coingecko API is used",
        cg_p="CoinGecko's on-chain API is the data source for every survival number. Each row is one job of the "
             "tracker; calls are counted by the tracker itself, one per request sent.",
        cg_ep="Endpoints", cg_drives="What it drives (page)", cg_calls="Calls made",
        cg_none="No calls recorded yet.",
        cg_off="stored, not shown on any page{since}",
        cg_off_since=" (collection paused since {d})",
        cg_in_rows="counted in the rows above",
        cg_more="Calls per day and per job: the judges' card",
        cg_attr="Powered by",
        sol_h="How Solana is used",
        sol_direct="Read straight from Solana (read-only JSON-RPC, no wallet, no signing):",
        sol_auth="mint and freeze authority of the token: {a} of the {p} pools in the store.",
        sol_auth_on="{k} of those {a} still had a mint or freeze authority set.",
        sol_hold="share held by the largest accounts: {r} pools.",
        sol_none="So far no pool in the store has a direct Solana read ({p} pools in the store).",
        sol_cg="Solana data that arrives through CoinGecko's on-chain API:",
        sol_cg_items=("every pool, price, candle and trade behind the survival numbers above",
                      "the largest-holder share for {c} pools, when the Solana node refused that read"),
        sol_note="The survival numbers come from CoinGecko's on-chain API, not from direct Solana reads. The tracker "
                 "reads chain data only: no wallet connection, no transaction.",
        sol_code="The tracker's code on GitHub",
        # 8.12. (HK-PLUS-ULAZI): the token check, one line in "How Solana is used" and one in "For the judges"
        sol_check="The token check reads Solana live for the token you check: one read-only call for the mint, the "
                  "graduation pool and, for pump.fun tokens, the bonding-curve account, with the slot it was read at.",
        run_check="Check one token yourself on the page {page}: paste the address of a token that just graduated. "
                  "From a clean copy, without a key:",
        run_h="For the judges",
        run_p="Run the tracker's offline tests from a clean copy (Python 3.10 or newer, standard library only, no key):",
        run_more="Every other step (local pages, sample data, your own key) is in the README on GitHub.",
        video="Demo video", track="Track",
        rd_h="README",
        rd_p="The README says what was built since 1 December, how the data is used and how to run everything. It is "
             "public in the GitHub repository.",
        rd_pw="The password below only opens this copy on the site.",
        rd_gh="Read the README on GitHub",
        rd_form="Password", rd_btn="Open the README",
        rd_off="The README opens on GitHub.",
        rd_wrong="That password is not right.",
        rd_many="Too many attempts. Try again in a few minutes.",
        rd_missing="The README file is not available on this server. Read it on GitHub.",
        disc="Data, not financial advice.",
        h_unit=("h", "d"),
    ),
    "hr": dict(
        title="Hackathon: Graduation Survival Tracker za suce Long Taila",
        desc="Sve za suce CoinGecko x Superteam Long Tail hackathona: što je tracker, brojke uživo, kako se koriste "
             "CoinGecko API i Solana te kako ga pokrenuti.",
        h1="Graduation Survival Tracker: za suce Long Taila",
        what=("Za koga: Solana trader koji vidi da pump.fun, letsbonk ili bags token izlazi s bonding krivulje i mora "
              "brzo odlučiti hoće li kupiti i koliko dugo držati.",
              "Pitanje na koje odgovara: koliko je tih tokena još živo nakon 1 sata, 6 sati, 1 dana, 3 dana i "
              "1 tjedna.",
              "Kako: svako bondanje koje nađemo pratimo do 7. dana, zajedno s mrtvima, a rezultat je javna stranica "
              "koja se osvježava svakih 10 minuta."),
        b_live="Otvori tracker uživo", b_repo="Javni GitHub repo", b_hack="Stranica hackathona",
        num_h="Brojke uživo", num_src="Iz trackerove baze, izračunato {t}.",
        n_tracked="praćenih bondanja", n_since="od {a}", n_24="živo nakon 24 h", n_7="živo nakon 7 dana",
        n_of="od {n} bondanja od {a} do {b}",
        hz_h="Preživljavanje po dobi", hz_age="Dob", hz_alive="Još živo", hz_n="Još praćeno (n)",
        hz_note="Udio svih {n} praćenih bondanja koji je još živ u svakoj dobi. n je koliko smo tokena pratili toliko "
                "dugo.",
        lp_h="Po launchpadu", lp="Launchpad", lp_n="Bondanja (n)", small="mali uzorak",
        new_h="Najnovija bondanja", tok="Token", age="Dob", st="Stanje", alive="živ", dead="mrtav nakon {h}",
        refreshed="Podaci zadnji put osvježeni {t}.",
        empty="Podaci se skupljaju. Brojke će se pojaviti ovdje čim tracker isprati prva bondanja.",
        computing="Brojke se računaju. Osvježi stranicu za minutu.",
        cg_h="Kako se koristi CoinGecko API",
        cg_p="CoinGeckov on-chain API je izvor podataka za svaku brojku preživljavanja. Svaki redak je jedan posao "
             "trackera; pozive broji sam tracker, jedan po poslanom zahtjevu.",
        cg_ep="Endpointi", cg_drives="Što pokreće (stranica)", cg_calls="Poziva",
        cg_none="Još nema zabilježenih poziva.",
        cg_off="spremljeno, ne prikazuje se ni na jednoj stranici{since}",
        cg_off_since=" (prikupljanje stoji od {d})",
        cg_in_rows="uračunato u retke iznad",
        cg_more="Pozivi po danu i po poslu: kartica za suce",
        cg_attr="Pokreće",
        sol_h="Kako se koristi Solana",
        sol_direct="Čitano izravno sa Solane (JSON-RPC samo za čitanje, bez novčanika, bez potpisa):",
        sol_auth="mint i freeze ovlast tokena: {a} od {p} poolova u bazi.",
        sol_auth_on="{k} od tih {a} još je imalo postavljenu mint ili freeze ovlast.",
        sol_hold="udio najvećih računa: {r} poolova.",
        sol_none="Zasad nijedan pool u bazi nema podatak pročitan izravno sa Solane ({p} poolova u bazi).",
        sol_cg="Solana podaci koji stižu kroz CoinGeckov on-chain API:",
        sol_cg_items=("svaki pool, cijena, svijeća i trade iza brojki preživljavanja gore",
                      "udio najvećih holdera za {c} poolova, kad je Solana čvor odbio to čitanje"),
        sol_note="Brojke preživljavanja dolaze iz CoinGeckova on-chain API-ja, ne iz izravnog čitanja Solane. Tracker "
                 "samo čita podatke s lanca: bez spajanja novčanika, bez transakcija.",
        sol_code="Kod trackera na GitHubu",
        sol_check="Provjera tokena čita Solanu uživo za token koji provjeravaš: jedan poziv samo za čitanje, za mint, "
                  "pool bondanja i, kod pump.fun tokena, račun bonding krivulje, uz slot u kojem je pročitano.",
        run_check="Provjeri jedan token sam na stranici {page}: zalijepi adresu tokena koji je upravo bondao. Iz "
                  "čiste kopije, bez ključa:",
        run_h="Za suce",
        run_p="Pokreni offline testove trackera iz čiste kopije (Python 3.10 ili noviji, samo standardna biblioteka, "
              "bez ključa):",
        run_more="Svi ostali koraci (lokalne stranice, uzorak podataka, vlastiti ključ) su u README-u na GitHubu.",
        video="Demo video", track="Kategorija",
        rd_h="README",
        rd_p="README opisuje što je napravljeno od 1. prosinca, kako se koriste podaci i kako sve pokrenuti. Javan je "
             "u GitHub repozitoriju.",
        rd_pw="Lozinka ispod otvara samo ovu kopiju na stranici.",
        rd_gh="Pročitaj README na GitHubu",
        rd_form="Lozinka", rd_btn="Otvori README",
        rd_off="README se otvara na GitHubu.",
        rd_wrong="Lozinka nije točna.",
        rd_many="Previše pokušaja. Pokušaj ponovno za nekoliko minuta.",
        rd_missing="README datoteka nije dostupna na ovom poslužitelju. Pročitaj ga na GitHubu.",
        disc="Podaci, ne financijski savjet.",
        h_unit=("h", "d"),
    ),
}

# What each of this project's jobs asks CoinGecko for and what it drives (longtail/jobs.py, deep.py). Wallet research
# and the market page also count calls in the same table; they are not part of this entry and are left out here.
JOB_ROWS = {
    "en": [
        ("live", "/onchain/pools/megafilter · /networks/solana/pools/multi · /pools/{pool}/ohlcv/hour, /minute · "
                 "/pools/{pool}/trades",
         "Finding each graduation, alive or dead now, the survival curves and table, “Latest graduations” and "
         "“First 30 minutes” (graduation survival page); the Graduation card on token pages"),
        ("hist", "/onchain/pools/megafilter (past hours, dead pools included) · /pools/{pool}/ohlcv/hour",
         "Past graduations with their 7-day path: survival by month, no survivorship bias (graduation survival page)"),
        ("deep_hist", "/pools/{pool}/ohlcv/minute · /pools/{pool}/trades (first 30 min)",
         "Minute candles of the first 6 hours and “First 30 minutes” for past graduations (graduation survival page)"),
        ("check", "/networks/solana/tokens/{token}/pools · /pools/{pool}/ohlcv/hour",
         "Token check (on request): the graduation pool of a token that is not in the sample yet and its path since "
         "graduation, at most two calls per check, none for a token already in the sample (token check page)"),
        ("meta", "/key", "Pacing of the collection and the judges' card"),
    ],
    "hr": [
        ("live", "/onchain/pools/megafilter · /networks/solana/pools/multi · /pools/{pool}/ohlcv/hour, /minute · "
                 "/pools/{pool}/trades",
         "Pronalazak svakog bondanja, živ ili mrtav sada, krivulje i tablica preživljavanja, „Najnovija bondanja” i "
         "„Prvih 30 minuta” (stranica preživljavanja); kartica bondanja na stranicama tokena"),
        ("hist", "/onchain/pools/megafilter (prošli sati, i mrtvi poolovi) · /pools/{pool}/ohlcv/hour",
         "Prošla bondanja s putem do 7. dana: preživljavanje po mjesecu, bez pristranosti preživjelih (stranica "
         "preživljavanja)"),
        ("deep_hist", "/pools/{pool}/ohlcv/minute · /pools/{pool}/trades (prvih 30 min)",
         "Minutne svijeće prvih 6 sati i „Prvih 30 minuta” za prošla bondanja (stranica preživljavanja)"),
        ("check", "/networks/solana/tokens/{token}/pools · /pools/{pool}/ohlcv/hour",
         "Provjera tokena (na zahtjev): pool bondanja tokena koji još nije u uzorku i njegov put od bondanja, najviše "
         "dva poziva po provjeri, nijedan za token koji je već u uzorku (stranica provjere tokena)"),
        ("meta", "/key", "Tempo prikupljanja i kartica za suce"),
    ],
}
OFF_ROW = {"en": "/pools/{pool}/ohlcv/second · /tokens/{token}/holders_chart · /networks/solana/trending_pools",
           "hr": "/pools/{pool}/ohlcv/second · /tokens/{token}/holders_chart · /networks/solana/trending_pools"}

CSS = """<style>
.hk-btns{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 4px}.hk-btns a{display:inline-block;padding:10px 14px;
border-radius:12px;border:1px solid var(--line);font-weight:620;text-decoration:none;color:var(--fg);background:#fff}
.hk-btns a.p{background:var(--acc);border-color:var(--acc);color:#fff}
.hk-what{margin:6px 0 0;padding-left:18px}.hk-what li{margin:4px 0}
.hk-hl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:10px 0 6px}
.hk-hl div{border:1px solid var(--line);border-radius:16px;padding:14px 14px 12px;background:#fff;min-width:0}
.hk-hl b{display:block;font-size:clamp(22px,4vw,32px);font-weight:800;line-height:1.05;font-variant-numeric:tabular-nums}
.hk-hl span{display:block;font-size:14px;margin-top:6px}.hk-hl small{display:block;color:var(--mut);font-size:12.5px;
margin-top:2px}
.hk-note{color:var(--mut);font-size:13.5px;margin:4px 0 0}
.hk-tw{overflow-x:auto;-webkit-overflow-scrolling:touch;max-width:100%;margin:6px 0 4px}
.hk-tw table{border-collapse:collapse;width:100%;font-size:14px}.hk-tw th,.hk-tw td{border-bottom:1px solid var(--line);
padding:8px 10px;text-align:left;vertical-align:top}.hk-tw td.n,.hk-tw th.n{text-align:right;
font-variant-numeric:tabular-nums;white-space:nowrap}.hk-tw code{font-size:12.5px;overflow-wrap:anywhere}
.hk-ep{min-width:220px}.hk-tag{display:inline-block;font-size:12px;color:var(--mut);border:1px solid var(--line);
border-radius:999px;padding:0 7px;margin-left:6px}
.hk-attr{font-size:14px;margin:6px 0 0}.hk-attr a{font-weight:620}
.hk-pre{background:var(--soft);border:1px solid var(--line);border-radius:12px;padding:12px 14px;overflow-x:auto;
font-size:13px;line-height:1.5;max-width:100%}
.hk-form{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}.hk-form input{min-height:42px;
padding:0 12px;border:1px solid var(--line);border-radius:10px;font-size:15px;min-width:0;flex:1 1 180px;max-width:320px}
.hk-form button{min-height:42px;padding:0 16px;border:0;border-radius:10px;background:var(--acc);color:#fff;
font-weight:620;cursor:pointer}.hk-msg{font-weight:620;margin:8px 0}
.hk-md{border:1px solid var(--line);border-radius:16px;padding:6px 16px 14px;background:#fff;overflow-wrap:anywhere;
margin-top:10px}.hk-md pre{background:var(--soft);padding:10px 12px;border-radius:10px;overflow-x:auto;font-size:13px}
.hk-md table{border-collapse:collapse}.hk-md th,.hk-md td{border:1px solid var(--line);padding:6px 8px;text-align:left}
.hk-md .hk-tw{margin:8px 0}
main{padding-bottom:140px}
@media(max-width:600px){.hk-hl{grid-template-columns:1fr 1fr}.hk-hl div:first-child{grid-column:1/-1}}
</style>"""


# ---------- data (read only) ------------------------------------------------------------------------------------------

def _lt():
    from ui import longtailpub
    return longtailpub


def _live():
    """(data, state) of the tracker page itself (ui/longtailpub.summary: same numbers, same cache)."""
    try:
        return _lt().summary()
    except Exception as e:  # noqa: BLE001 - a broken store shows "being collected", never a 500
        print(f"hackathon: zivo: {type(e).__name__}: {e}"[:200], flush=True)
        return None, "empty"


def _usage():
    try:
        return _lt().usage()
    except Exception as e:  # noqa: BLE001
        print(f"hackathon: pozivi: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def solana_counts():
    """{"pools", "auth", "auth_on", "rpc_holders", "cg_holders"} counted by source in the tracker's pools table (one
    read-only query, kept SOLANA_TTL_S), or None without a store."""
    LT = _lt()
    path = LT.db_path()
    with _sol_lock:
        if _sol["db"] == path and _sol["data"] is not None and time.time() - _sol["t"] < SOLANA_TTL_S:
            return _sol["data"]
    con = LT._ro(path)
    if con is None:
        return None
    try:
        r = LT._q(con, "SELECT COUNT(*), SUM(mint_auth IS NOT NULL), SUM(mint_auth=1 OR freeze_auth=1), "
                       "SUM(holders_src LIKE 'rpc@%'), SUM(holders_src LIKE 'coingecko@%') FROM pools")
    finally:
        con.close()
    if not r:
        return None
    row = r[0]
    data = {"pools": int(row[0] or 0), "auth": int(row[1] or 0), "auth_on": int(row[2] or 0),
            "rpc_holders": int(row[3] or 0), "cg_holders": int(row[4] or 0)}
    with _sol_lock:
        _sol.update(t=time.time(), db=path, data=data)
    return data


def _paused_since():
    """The date the stored-but-unshown reads were paused (package "disk", longtail/paused.py), or None."""
    try:
        from longtail import paused
    except Exception:  # noqa: BLE001 - before that package is merged: no date
        return None
    try:
        cfg = paused.config()
        off = [k for k in ("seconds", "holders", "trending") if not (cfg.get("collect") or {}).get(k)]
        return (cfg.get("paused_since") or getattr(paused, "SINCE", None)) if off else None
    except Exception:  # noqa: BLE001
        return getattr(paused, "SINCE", None)


# ---------- formatting ------------------------------------------------------------------------------------------------

def _num(x, lang):
    s = f"{int(x or 0):,}"
    return s if lang == "en" else s.replace(",", ".")


def _pct(x, lang):
    if x is None:
        return "–"
    v = x * 100
    s = f"{v:.{1 if 0 < v < 10 else 0}f}"
    return s + "%" if lang == "en" else s.replace(".", ",") + " %"


def _date(ts, lang):
    t = time.gmtime(ts)
    if lang == "en":
        return time.strftime("%d %b %Y", t).lstrip("0")
    return f"{t.tm_mday}. {t.tm_mon}. {t.tm_year}."


def _stamp(ts):
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(ts))


def _hours(h, lang):
    if h is None:
        return "–"
    if h < 1:
        return f"{h * 60:.0f} min"
    s = f"{h:.1f} h" if h < 48 else f"{h / 24:.1f} d"
    return s if lang == "en" else s.replace(".", ",")


def _ago(sec):
    h = sec / 3600
    if h < 1:
        return f"{max(1, int(sec / 60))} min"
    return f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} d"


def _a(href, text, cls=None, ext=False):
    c = f" class={cls}" if cls else ""
    x = ' target=_blank rel="noopener"' if ext else ""
    return f'<a{c} href="{esc(href)}"{x}>{esc(text)}</a>'


def _tw(table):
    return f"<div class=hk-tw>{table}</div>"


CHECK_CMD = "python3 -m longtail.check <mint>"


def _check_page(lang):
    """(path, title) of the token check page (ui/ltcheck), or None when that module is missing or broken."""
    try:
        from ui import ltcheck
        return ltcheck.PATHS[lang], ltcheck.T[lang]["title"]
    except Exception:  # noqa: BLE001 - the judges' page never breaks because of the check module
        return None


# ---------- sections --------------------------------------------------------------------------------------------------

def _what(lang):
    t = T[lang]
    items = "".join(f"<li>{esc(s)}</li>" for s in t["what"])
    btns = (_a(TRACKER[lang], t["b_live"], "p") + _a(REPO_URL, t["b_repo"], ext=True)
            + _a(HACKATHON_URL, t["b_hack"], ext=True))
    return f"<ul class=hk-what>{items}</ul><div class=hk-btns>{btns}</div>"


def _numbers(lang, now):
    t = T[lang]
    head = f"<h2 id=numbers class=s>{t['num_h']}</h2>"
    d, state = _live()
    a = (d or {}).get("all") or {}
    if not d or not a.get("n"):
        msg = t["computing"] if state == "computing" else t["empty"]
        return head + f"<p class=hk-msg>{esc(msg)}</p>"
    cp = a.get("cp") or {}
    n, first, last = a["n"], a.get("first_ts"), a.get("last_ts")
    of = t["n_of"].format(n=_num(n, lang), a=_date(first, lang), b=_date(last, lang)) if first and last else ""
    tiles = [(_num(n, lang), t["n_tracked"], t["n_since"].format(a=_date(first, lang)) if first else "")]
    for key, lab in (("24", "n_24"), ("168", "n_7")):
        c = cp.get(key) or {}
        tiles.append((_pct(c.get("survival"), lang), t[lab], f"n = {_num(c.get('at_risk'), lang)} · {of}"))
    out = [head, "<div class=hk-hl>" + "".join(f"<div><b>{esc(v)}</b><span>{esc(k)}</span><small>{esc(s)}</small></div>"
                                               for v, k, s in tiles) + "</div>"]
    out.append(f"<p class=hk-note>{esc(t['num_src'].format(t=_stamp(d.get('computed') or now)))} "
               f"{t['cg_attr']} {_a(CG_API_URL, 'CoinGecko API', ext=True)}.</p>")
    rows = []
    for key, lab in (("1", "1 h"), ("6", "6 h"), ("24", "24 h"), ("72", "3 d"), ("168", "7 d")):
        c = cp.get(key)
        if c:
            rows.append(f"<tr><td>{lab}</td><td class=n>{_pct(c.get('survival'), lang)}</td>"
                        f"<td class=n>{_num(c.get('at_risk'), lang)}</td></tr>")
    if rows:
        out.append(f"<h3>{t['hz_h']}</h3>" + _tw(f"<table><tr><th>{t['hz_age']}</th><th class=n>{t['hz_alive']}</th>"
                                                f"<th class=n>{t['hz_n']}</th></tr>{''.join(rows)}</table>")
                   + f"<p class=hk-note>{esc(t['hz_note'].format(n=_num(n, lang)))}</p>")
    lps = d.get("launchpads") or {}
    if lps:
        small_n = getattr(_lt(), "SMALL_N", 100)
        lrows = []
        for lp, g in sorted(lps.items(), key=lambda x: -(x[1] or {}).get("n", 0)):
            if not g:
                continue
            gcp = g.get("cp") or {}
            tag = f"<span class=hk-tag>{t['small']}</span>" if g.get("n", 0) < small_n else ""
            lrows.append(f"<tr><td>{esc(lp)}{tag}</td><td class=n>{_num(g.get('n'), lang)}</td>"
                         f"<td class=n>{_pct((gcp.get('24') or {}).get('survival'), lang)}</td>"
                         f"<td class=n>{_pct((gcp.get('168') or {}).get('survival'), lang)}</td></tr>")
        if lrows:
            out.append(f"<h3>{t['lp_h']}</h3>" + _tw(f"<table><tr><th>{t['lp']}</th><th class=n>{t['lp_n']}</th>"
                                                    f"<th class=n>{t['n_24']}</th><th class=n>{t['n_7']}</th></tr>"
                                                    f"{''.join(lrows)}</table>"))
    latest = (d.get("latest") or [])[:5]
    if latest:
        lr = []
        for p in latest:
            if p.get("event") is not None:
                st = t["dead"].format(h=_hours(p["event"], lang))
            else:
                st = t["alive"]
            lr.append(f"<tr><td>{esc((p.get('name') or '?')[:40])}</td><td>{esc(p.get('launchpad') or '–')}</td>"
                      f"<td class=n>{_ago(max(0, now - (p.get('created_ts') or now)))}</td><td>{esc(st)}</td></tr>")
        out.append(f"<h3>{t['new_h']}</h3>" + _tw(f"<table><tr><th>{t['tok']}</th><th>{t['lp']}</th>"
                                                 f"<th class=n>{t['age']}</th><th>{t['st']}</th></tr>{''.join(lr)}"
                                                 f"</table>"))
    out.append(f"<p class=hk-note>{esc(t['refreshed'].format(t=_stamp(d.get('computed') or now)))}</p>")
    return "".join(out)


def _coingecko(lang):
    t = T[lang]
    head = f"<h2 id=coingecko class=s>{t['cg_h']}</h2><p class=hk-note>{esc(t['cg_p'])}</p>"
    u = _usage() or {}
    jobs = u.get("jobs") or {}
    rows = []
    for job, eps, drives in JOB_ROWS[lang]:
        n = jobs.get(job)
        if not n:
            continue
        rows.append(f"<tr><td class=hk-ep><code>{esc(eps)}</code></td><td>{esc(drives)}</td>"
                    f"<td class=n>{_num(n, lang)}</td></tr>")
    if rows:
        since = _paused_since()
        off = t["cg_off"].format(since=t["cg_off_since"].format(d=_date_iso(since, lang)) if since else "")
        rows.append(f"<tr><td class=hk-ep><code>{esc(OFF_ROW[lang])}</code></td><td>{esc(off)}</td>"
                    f"<td class=n>{esc(t['cg_in_rows'])}</td></tr>")
        days = [day for day, _x in (u.get("days") or [])]
        span = f" ({days[0]} – {days[-1]}, UTC)" if days else ""
        table = _tw(f"<table><tr><th>{t['cg_ep']}</th><th>{t['cg_drives']}</th><th class=n>{t['cg_calls']}{span}"
                    f"</th></tr>{''.join(rows)}</table>")
    else:
        table = f"<p class=hk-msg>{esc(t['cg_none'])}</p>"
    attr = (f"<p class=hk-attr>{t['cg_attr']} {_a(CG_API_URL, 'CoinGecko API', ext=True)} · "
            f"{_a(API_CARD, t['cg_more'])}</p>")
    return head + table + attr


def _date_iso(s, lang):
    try:
        return _date(time.mktime(time.strptime(str(s), "%Y-%m-%d")) - time.timezone, lang)
    except (ValueError, OverflowError):
        return esc(str(s))


def _solana(lang):
    t = T[lang]
    out = [f"<h2 id=solana class=s>{t['sol_h']}</h2>"]
    try:
        c = solana_counts()
    except Exception as e:  # noqa: BLE001
        print(f"hackathon: solana: {type(e).__name__}: {e}"[:200], flush=True)
        c = None
    c = c or {"pools": 0, "auth": 0, "auth_on": 0, "rpc_holders": 0, "cg_holders": 0}
    p = _num(c["pools"], lang)
    if c["auth"] or c["rpc_holders"]:
        items = [t["sol_auth"].format(a=_num(c["auth"], lang), p=p)]
        if c["auth"]:
            items[0] += " " + t["sol_auth_on"].format(k=_num(c["auth_on"], lang), a=_num(c["auth"], lang))
        items.append(t["sol_hold"].format(r=_num(c["rpc_holders"], lang)))
        out.append(f"<p>{esc(t['sol_direct'])}</p><ul>" + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>")
    else:
        out.append(f"<p>{esc(t['sol_none'].format(p=p))}</p>")
    cg = [t["sol_cg_items"][0]]
    if c["cg_holders"]:
        cg.append(t["sol_cg_items"][1].format(c=_num(c["cg_holders"], lang)))
    out.append(f"<p>{esc(t['sol_cg'])}</p><ul>" + "".join(f"<li>{esc(x)}</li>" for x in cg) + "</ul>")
    ck = _check_page(lang)
    if ck:
        out.append(f"<p>{esc(t['sol_check'])} {_a(ck[0], ck[1])} · <code>{esc(CHECK_CMD)}</code></p>")
    out.append(f"<p class=hk-note>{esc(t['sol_note'])} {_a(CODE_URL, t['sol_code'], ext=True)}.</p>")
    return "".join(out)


def _judges(lang):
    t = T[lang]
    cmd = ("git clone --depth 1 " + REPO_URL + "\ncd crypto-bot\n"
           "python3 -m unittest tests.test_longtail_offline tests.test_longtailui_offline")
    out = [f"<h2 id=judges class=s>{t['run_h']}</h2><p>{esc(t['run_p'])}</p><pre class=hk-pre>{esc(cmd)}</pre>",
           f"<p>{esc(t['run_more'])} {_a(README_URL, t['rd_gh'], ext=True)}.</p>"]
    ck = _check_page(lang)
    if ck:
        pre, post = esc(t["run_check"]).split("{page}", 1)
        out.append(f"<p>{pre}{_a(ck[0], ck[1])}{post} <code>{esc(CHECK_CMD)}</code></p>")
    extra = []
    video = (os.environ.get("HACKATHON_VIDEO_URL") or "").strip()
    if re.fullmatch(r"https://[^\s\"'<>]{4,300}", video):
        extra.append(f"<li>{esc(t['video'])}: {_a(video, video, ext=True)}</li>")
    track = (os.environ.get("HACKATHON_TRACK") or "").strip()
    if track:
        extra.append(f"<li>{esc(t['track'])}: {esc(track[:120])}</li>")
    if extra:
        out.append("<ul>" + "".join(extra) + "</ul>")
    return "".join(out)


def _readme_section(lang, msg=None, readme=None):
    t = T[lang]
    out = [f"<h2 id=readme class=s>{t['rd_h']}</h2><p>{esc(t['rd_p'])}</p>"]
    if readme is not None:
        out.append(f"<div class=hk-md>{readme}</div>")
        return "".join(out)
    if not _password():
        out.append(f"<p>{esc(t['rd_off'])} {_a(README_URL, t['rd_gh'], ext=True)}.</p>")
        return "".join(out)
    if msg:
        out.append(f"<p class=hk-msg role=alert>{esc(msg)}</p>")
    out.append(f"<p>{esc(t['rd_pw'])}</p>")   # only where the form follows (8.12.)
    out.append(f"<form class=hk-form method=post action=\"{PATHS[lang]}#readme\"><label for=hk-p>{t['rd_form']}</label>"
               "<input id=hk-p type=password name=p autocomplete=off required maxlength=200>"
               f"<button type=submit>{t['rd_btn']}</button></form>"
               f"<p class=hk-note>{_a(README_URL, t['rd_gh'], ext=True)}</p>")
    return "".join(out)


def page(lang="en", msg=None, readme=None, now=None):
    """The whole page (str). msg: one plain sentence above the form; readme: the rendered README (after the password)."""
    from ui import public as P
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    now = now or time.time()
    parts = [CSS, f"<section class=ph1><h1>{esc(t['h1'])}</h1>{_what(lang)}</section>"]
    for fn in (lambda: _numbers(lang, now), lambda: _coingecko(lang), lambda: _solana(lang), lambda: _judges(lang)):
        try:
            parts.append(fn())
        except Exception as e:  # noqa: BLE001 - one broken section never takes the page down
            print(f"hackathon: {type(e).__name__}: {e}"[:200], flush=True)
    parts.append(_readme_section(lang, msg, readme))
    parts.append(f"<p class=hk-note style='margin-top:18px'>{esc(t['disc'])}</p>")
    return P._shell(lang, t["title"], t["desc"], PATHS["en"], PATHS["hr"], "".join(parts), noindex=True)


# ---------- README behind a password ----------------------------------------------------------------------------------

def _password():
    return os.environ.get("HACKATHON_README_PASS") or ""


def _allow(addr, now=None):
    """True when `addr` may try once more (and counts this try); at most ATTEMPTS per WINDOW_S."""
    now = now or time.time()
    addr = (addr or "-")[:64]
    with _tries_lock:
        if len(_tries) > MAX_ADDRS:
            for k in [k for k, v in _tries.items() if not v or v[-1] < now - WINDOW_S]:
                del _tries[k]
            if len(_tries) > MAX_ADDRS:
                _tries.clear()
        seen = [x for x in _tries.get(addr, []) if x > now - WINDOW_S]
        if len(seen) >= ATTEMPTS:
            _tries[addr] = seen
            return False
        seen.append(now)
        _tries[addr] = seen
        return True


def readme_html():
    """The root README.md rendered (str), or None when the file is not there."""
    try:
        with open(README_PATH, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    return render_md(text)


def post(lang, typed, addr):
    """(html, opened) for a POST of the README form. The typed value is only compared, never logged or echoed."""
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    want = _password()
    if not want:
        return page(lang), False
    if not _allow(addr):
        return page(lang, msg=t["rd_many"]), False
    ok = hmac.compare_digest((typed or "").encode("utf-8"), want.encode("utf-8"))
    if not ok:
        time.sleep(WRONG_DELAY_S)
        return page(lang, msg=t["rd_wrong"]), False
    html = readme_html()
    if html is None:
        return page(lang, msg=t["rd_missing"]), False
    return page(lang, readme=html), True


# ---------- a small Markdown renderer (standard library) --------------------------------------------------------------

_SAFE_URL = re.compile(r"(https?://|mailto:|#|/)[^\s\"'<>]*|[A-Za-z0-9_.\-][^\s\"'<>:]*", re.I)


def _url(u):
    """A link target that is safe to put in href (escaped text in, escaped text out), or None. Relative paths point
    into the repository on GitHub."""
    u = u.strip()
    if not _SAFE_URL.fullmatch(u) or u.lower().startswith(("javascript", "data", "vbscript")):
        return None
    if u.startswith(("http://", "https://", "mailto:", "#")):
        return u
    if u.startswith("/"):
        return REPO_URL + "/blob/main" + u
    return REPO_URL + "/blob/main/" + u.lstrip("./")


def _inline(s):
    """Inline Markdown on one escaped line: code, images (as links), links, bold, italic."""
    s = esc(s)
    held = []   # finished pieces (code, links) kept out of the later patterns

    def hold(html):
        held.append(html)
        return f"\x00{len(held) - 1}\x00"
    s = re.sub(r"`([^`]+)`", lambda m: hold(f"<code>{m.group(1)}</code>"), s)

    def img(m):
        u = _url(m.group(2))
        alt = m.group(1) or m.group(2)
        return hold(f'<a href="{u}" rel="noopener" target=_blank>{alt}</a>') if u else alt
    s = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", img, s)

    def link(m):
        u = _url(m.group(2))
        if not u:
            return m.group(1)
        ext = "" if u.startswith("#") else ' rel="noopener" target=_blank'
        return hold(f'<a href="{u}"{ext}>{m.group(1)}</a>')
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)
    s = re.sub(r"(?<![\w/])(https://[^\s<>\"'\x00]+[^\s<>\"'.,;:)\x00])",
               lambda m: hold(f'<a href="{m.group(1)}" rel="noopener" target=_blank>{m.group(1)}</a>'), s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?!\*)", r"<em>\1</em>", s)
    return re.sub(r"\x00(\d+)\x00", lambda m: held[int(m.group(1))], s)


def _cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def render_md(text):
    """Markdown -> HTML for the README: headings, paragraphs, lists, code blocks, links, tables, block quotes, rules;
    images become links. Every piece of text is escaped first; raw HTML in the file shows as text; comments go."""
    text = re.sub(r"(?s)<!--.*?-->", "", text.replace("\r\n", "\n"))
    lines = text.split("\n")
    out, para, i = [], [], 0

    def flush():
        if para:
            out.append("<p>" + " ".join(_inline(x) for x in para) + "</p>")
            para.clear()
    while i < len(lines):
        line = lines[i]
        st = line.strip()
        if st.startswith("```"):
            flush()
            j, code = i + 1, []
            while j < len(lines) and not lines[j].strip().startswith("```"):
                code.append(lines[j])
                j += 1
            out.append("<pre><code>" + esc("\n".join(code)) + "</code></pre>")
            i = j + 1
            continue
        if not st:
            flush()
            i += 1
            continue
        m = re.match(r"(#{1,6})\s+(.*?)\s*#*$", st)
        if m:
            flush()
            lvl = min(6, len(m.group(1)) + 1)   # the page's own h1 stays the only h1
            out.append(f"<h{lvl}>{_inline(m.group(2))}</h{lvl}>")
            i += 1
            continue
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", st):
            flush()
            out.append("<hr>")
            i += 1
            continue
        if st.startswith("|") and i + 1 < len(lines) and re.fullmatch(r"\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?",
                                                                     lines[i + 1].strip()):
            flush()
            head = _cells(st)
            rows, j = [], i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                rows.append(_cells(lines[j]))
                j += 1
            th = "".join(f"<th>{_inline(c)}</th>" for c in head)
            trs = "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows)
            out.append(f"<div class=hk-tw><table><tr>{th}</tr>{trs}</table></div>")
            i = j
            continue
        m = re.match(r"\s*([-*+]|\d+[.)])\s+(.*)", line)
        if m:
            flush()
            tag = "ol" if m.group(1)[0].isdigit() else "ul"
            items, j = [], i
            while j < len(lines):
                mm = re.match(r"\s*([-*+]|\d+[.)])\s+(.*)", lines[j])
                if mm and (mm.group(1)[0].isdigit()) == (tag == "ol"):
                    items.append([mm.group(2)])
                elif mm or not lines[j].strip() or lines[j].strip().startswith(("```", "#", "|")):
                    break
                elif lines[j].startswith((" ", "\t")) and items:
                    items[-1].append(lines[j].strip())
                else:
                    break
                j += 1
            out.append(f"<{tag}>" + "".join("<li>" + " ".join(_inline(x) for x in it) + "</li>" for it in items)
                       + f"</{tag}>")
            i = j
            continue
        if st.startswith(">"):
            flush()
            q, j = [], i
            while j < len(lines) and lines[j].strip().startswith(">"):
                q.append(lines[j].strip()[1:].strip())
                j += 1
            out.append("<blockquote><p>" + " ".join(_inline(x) for x in q if x) + "</p></blockquote>")
            i = j
            continue
        para.append(st)
        i += 1
    flush()
    return "\n".join(out)
