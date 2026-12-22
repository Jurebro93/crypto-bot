"""The "Hackathon" page for the judges of the CoinGecko x Superteam "Long Tail" hackathon (owner, 8.12.2026).

  /hackathon (EN), /hr/hackathon (HR)   one page with everything a judge needs: what the Graduation Survival Tracker
                                         is, its live numbers, how the CoinGecko API and Solana are used, how to run it,
                                         and the repository README behind a password (POST to the same address).

Data: only what the tracker already stores, read through ui/longtailpub (summary(), usage(), _ro/_q: read only, never
creates the database). No API call is made to build this page.
Graduation Survival 2 (9.12.2026): when summary() carries the "lt2" part, the page opens with five headline tiles and
four compact charts (ui/longtailpub.figure) and a form for the token check; every value is shown only when it is ripe
("being filled" otherwise) and no tile or table takes one from the "as found" numbers (a chart of the tracker
may draw them as its grey line, marked as too high). Without that part, or without figure(), the
page is the one from before with the same ripeness rule. No wallet address is ever on this page: a chart whose HTML
holds an address-like string is left out. With that part "For the judges" also says how much of the sample is pump.fun
and gives the method in plain words and, when longtail.lt2 offers them, the two data files (data.json, survival.csv)
and the read-only counts command.
Indexing: noindex, nofollow (meta and X-Robots-Tag from run_ui; 9.12.: the whole cluster follows nothing), not in the
sitemap, robots.txt untouched. Menu (9.12., HK-STRANICE): "Hackathon (judges)" is the first group of the site menu
(nav_group, nav_items: this page and the tracker) while MENU below is on.
22.12.: MENU is off and run_ui sends every address of the cluster to the tracker (hackathon_redirect), so nothing here
is served any more; the files go in a later clean-up.
Cluster (9.12., HK-STRANICE): the bar of ui/hkbar on top; the main finding with the yellow boxes and three winners come
from the analysis cache through ui/hkpages (its subpages: what to do now, winners, wallets, CoinGecko API); the token
check form is block 2; the two key charts of the tracker stay (the other two are on the tracker).
README: its judges' part (judges_part: no operator settings, nothing below the entry) is shown only in the answer to
a POST with the right password (setting HACKATHON_README_PASS, compared with hmac.compare_digest). Without that
setting there is no form (fail closed, no default). The typed value is never logged, stored or echoed. At most ATTEMPTS tries per address per WINDOW_S, kept in memory.
Never shown: weights, thresholds, formulas, costs, keys, setting names, wallet addresses.
"""
import hmac
import importlib
import math
import os
import re
import threading
import time

from ui.html import esc

PATHS = {"en": "/hackathon", "hr": "/hr/hackathon"}
MENU = False   # 22.12. (owner: "makni stranicu za suce"): no menu group, footer link or home banner; run_ui redirects
TRACKER = {"en": "/graduation-survival", "hr": "/hr/prezivljavanje-nakon-bondanja"}
API_CARD = "/graduation-survival/api-usage"
CG_PAGE = {"en": "/hackathon/coingecko", "hr": "/hr/hackathon/coingecko"}   # 9.12. (HK-STRANICE)
HACKATHON_URL = "https://superteam.fun/earn/hackathon/long-tail"
REPO_URL = "https://github.com/Jurebro93/crypto-bot"
README_URL = REPO_URL + "#readme"
CODE_URL = REPO_URL + "/tree/main/longtail"
CG_API_URL = "https://www.coingecko.com/en/api/"   # 14.12. (review): the address every other credit of the entry has
# 14.12. (HK-PRIJAVA): the track's wording of the source credit ("Data by CoinGecko API", the whole phrase a link);
# the brand phrase stays in English on the Croatian page too
CG_CREDIT = "Data by CoinGecko API"
GT_URL = "https://www.geckoterminal.com/solana/pools"   # 9.12. (HK5): the mark next to CoinGecko's, where its data is
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README_PATH = os.path.join(ROOT, "README.md")

ATTEMPTS, WINDOW_S = 10, 600     # README password: tries per address per window (memory only)
WRONG_DELAY_S = 1.0              # fixed pause before a "wrong password" answer
MAX_ADDRS = 5000                 # the attempt table never grows past this many addresses
SOLANA_TTL_S = 600
ETA_MAX_S = 120 * 86400          # "first value about <date>" only for a date within four months
_tries = {}
_tries_lock = threading.Lock()
_sol = {"t": 0.0, "db": None, "data": None}
_sol_lock = threading.Lock()


def menu_on():
    return MENU and os.environ.get("HACKATHON_MENU", "1").strip() != "0"


NAV = {   # 9.12. (HK-STRANICE): the first group of the site menu while MENU is on (ui/sitenav.groups)
    "en": ("Hackathon (judges)", "Findings, winners, wallets and the token check for the Long Tail judges",
           "Hackathon for judges", "Graduation survival", "pump.fun, letsbonk, bags after bonding"),
    "hr": ("Hackathon (suci)", "Nalazi, pobjednici, novčanici i provjera tokena za suce Long Taila",
           "Hackathon za suce", "Preživljavanje nakon bondanja", "pump.fun, letsbonk, bags nakon bondanja"),
}


def nav_group(lang):
    """ui/sitenav: (label, hub, description) of the Hackathon group, first in the menu; None when MENU is off."""
    if not menu_on():
        return None
    lang = "en" if lang == "en" else "hr"
    return NAV[lang][0], PATHS[lang], NAV[lang][1]


def nav_items(lang):
    """ui/sitenav plugin: the two rows of the Hackathon group, the judges' page (the group's hub) and the tracker,
    which leaves Market while the group is there (9.12.: the menu gets shorter, not longer)."""
    if not menu_on():
        return []
    lang = "en" if lang == "en" else "hr"
    g = NAV[lang]
    return [("hackathon", PATHS[lang], g[2], g[1]), ("hackathon", TRACKER[lang], g[3], g[4])]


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
              # 14.12. (judge check): 30, 60 and 90 days are not an answer yet (the tile gives the first date)
              "The question it answers: how many of these tokens are still alive after 1 hour, 1 day and 7 days "
              "(30, 60 and 90 days are still being collected), how they die and who launches them again.",
              "How: every graduation we find is followed with hour candles to day 7 and day candles to day 90, dead "
              "ones included, and the numbers are computed again every 10 minutes."),
        b_live="Open the tracker", b_repo="Public GitHub repo", b_hack="Hackathon page", b_check="Check a token",
        b_video="Watch the demo (under 3 min)",   # 14.12. (judge check): the video was only a bare URL far down
        # 9.12. (HK5): the headline finding under the title, from the tracker's complete cohort at 7 days (never a
        # sample number); the collecting sentence while too few graduations are 7 days old
        hl="Of 100 graduations we followed for 7 days, {a} rugged in the first 6 hours, {b} died slowly and {c} still "
           "trade after 7 days (n = {n}, graduations seen from the start).",
        hl_wait="Rugs in the first 6 hours, slow deaths and survival to 7 days: collecting. The numbers appear here as "
                "soon as enough graduations are 7 days old.",
        # 14.12. (second round): under the headline, a link to the note on the 7-day counts (bl_why, id=why7)
        hl_why="Why the counts of alive at 7 days differ a little on this page",
        # 9.12. (HK5): which part of the page answers which judging criterion
        ix_h="Judging criteria on this page:", ix_use="Usefulness", ix_cg="CoinGecko data", ix_sol="Solana",
        ix_exec="Execution", ix_design="Design and demo",
        # 9.12. (HK5): the source under each number and chart
        src="Source:", src_hour="CoinGecko onchain OHLCV (GeckoTerminal), hourly candles",
        src_day="CoinGecko onchain OHLCV (GeckoTerminal), daily candles",
        src_curve="CoinGecko onchain OHLCV (GeckoTerminal), hourly and daily candles",
        src_min="CoinGecko onchain OHLCV (GeckoTerminal), minute candles",
        src_where="CoinGecko onchain OHLCV and pool data (GeckoTerminal)",
        src_cr="CoinGecko onchain token info and the token's curve account on Solana",
        # 9.12. (HK5): alive above or below the graduation price, one sentence (the chart is on the tracker)
        bl="Alive, but below the graduation price? At {age}, of {n} graduations seen from the start and old enough: "
           "{a} at or above their graduation price, {b} alive below it, {c} dead.",
        bl_more="1, 3 and 7 days on the tracker",
        # 14.12. (judge check): 42 alive in the rug split, 33 alive here and 2.3 % on the curve read as a contradiction
        bl_why="The counts of alive at 7 days differ a little between the blocks of this page, because each rests on "
               "its own group: the split into rug and slow death takes the graduations whose first 6 hours were read "
               "in minutes, this line leaves out a token that is alive but has no price at exactly that age, and the "
               "survival curve counts each graduation from when we first saw it.",
        num_h="Live numbers", num_src="From the tracker's own store, computed {t}.",
        n_tracked="graduations tracked", n_since="since {a}", n_24="alive after 24 h", n_7="alive after 7 days",
        n_of="of {n} graduations from {a} to {b}",
        hz_h="Survival at each age", hz_age="Age", hz_alive="Still alive", hz_n="Still followed (n)",
        hz_note="Share of all {n} tracked graduations still alive at each age. n is how many tokens we have followed "
                "that long.",
        lp_h="By launchpad", lp="Launchpad", lp_n="Graduations (n)", small="small sample",
        lp_n2="Graduations found", lp_note="Each share counts graduations from the age we first saw them; n under it is "
                                           "how many were old enough.",
        new_h="Freshest graduations", tok="Token", age="Age", st="Status", alive="alive", dead="dead after {h}",
        refreshed="Data last refreshed {t}.",
        # LT2: the answers first (tiles), four charts, the check form; "being filled" instead of an unripe value
        ld_h="The answers first",
        ld_1="alive after 1 day", ld_7="alive after 7 days", ld_30="alive after 30 days",
        ld_rug="rugged in their first 6 hours", ld_cr="from a wallet that graduated a token before",
        ld_fill="being filled", ld_young="not enough tokens old enough yet", ld_eta="first value about {d}",
        ld_about="about {p}", ld_since="graduations since {a}", ld_all="all tracked graduations",
        ld_later="found later, counted from the day we found them",
        ld_rug_n="{k} of {n} measured graduations at least 6 hours old",
        ld_cr_n="{k} of {n} graduations with a known creator",
        ld_known="known for {x} of {y}",
        # 14.12. (judge check): the creator read is done for nearly every graduation, but a creator wallet is known
        # for fewer (the tracker's own count); "known for 13,826" next to "n = 12,471" read as two different facts
        ld_read="creator read for {x} of {y}",
        ld_line="pump.fun graduations since {a} ({n}; letsbonk and bags: only a few found so far).",
        ld_line_all="Graduations since {a} ({n}).",
        ld_entry="Each graduation counts from the moment we first saw it.",
        fg_curve="How many are still alive", fg_rugs="Rug or slow death",
        fg_where="At which market value they die", fg_creators="Do the same wallets launch again",
        fg_more="Full chart and table",
        try_h="Check one token",
        try_p="Paste a token address: you see if it graduated, whether it is still alive, who launched it and "
              "whether it was a rug in its first 6 hours.",
        hz_band="Range", hz_n2="Old enough to count (n)",
        hz_note2="Share of graduations still alive at each age; each graduation counts from the moment we first saw "
                 "it. n is how many graduations are old enough for that age. After 7 days: graduations we found "
                 "later, counted from the day we found them.",
        lp_few="too few so far",
        empty="Data is being collected. The numbers appear here as soon as the tracker has followed its first "
              "graduations.",
        computing="The numbers are being computed. Reload the page in a minute.",
        cg_h="How Coingecko API is used",
        cg_p="CoinGecko's on-chain API is the data source for every survival number. Each row is one job of the "
             "tracker; calls are counted by the tracker itself, one per request sent.",
        cg_ep="Endpoints", cg_drives="What it drives (page)", cg_calls="Calls made",
        cg_none="No calls recorded yet.",
        cg_off_since=" (collection paused since {d})",
        cg_in_rows="counted in the rows above",
        cg_total="Total of the calls in this table",   # 9.12. (HK5): the sum of the rows the page shows
        cg_more="Calls per day and per job: the judges' card",
        cg_all="Every MemeSonar page built on CoinGecko data", all_numbers="All numbers on the tracker",
        sol_h="How Solana is used",
        sol_direct="Read straight from Solana (read-only JSON-RPC, no wallet, no signing):",
        sol_auth="mint and freeze authority of the token: {a} of the {p} pools in the store.",
        sol_auth_on="{k} of those {a} still had a mint or freeze authority set.",
        # 14.12. (second round): the pools table holds every pool stored; the graduations are fewer (longtailpub.
        # _pool_fates_today: a price path, analyze.is_grad on the starting value, analyze.first_per_token)
        sol_pools="The store holds more pools than the tracker counts graduations: a token counts once, by its first "
                  "pool, and only with a price path and a starting market value that fits a graduation.",
        sol_hold="share held by the largest accounts: {r} pools.",
        # 14.12. (judge check): the strongest chain read was missing here, and "0 pools" stood in its place
        sol_hold_none="share held by the largest accounts: no pool has this read from the Solana node so far (the "
                      "public node rate-limits it).",
        sol_fb="the first {k} buyers of a graduation, read from the pool's own transaction history on Solana: "
               "{n} graduations so far.",
        sol_fb_more="See Wallets",
        sol_none="So far no pool in the store has a direct Solana read ({p} pools in the store).",
        sol_cg="Solana data that arrives through CoinGecko's on-chain API:",
        sol_cg_items=("every pool, price, candle and trade behind the survival numbers above",
                      "the largest-holder share for {c} pools, when the Solana node refused that read"),
        sol_note="The survival numbers come from CoinGecko's on-chain API, not from direct Solana reads. The tracker "
                 "reads chain data only: no wallet connection, no transaction.",
        sol_code="The tracker's code on GitHub",
        # 8.12. (HK-PLUS-ULAZI): the token check, one line in "How Solana is used" and one in "For the judges"
        # 14.12. (second round): the read is sent once more on a timeout, and a silent node no longer leaves the
        # line empty when the same token was read in the last 10 minutes (longtail/check.py, LAST_READ_S)
        sol_check="The token check reads Solana live for the token you check: one read-only request for the mint, "
                  "the graduation pool and, for pump.fun tokens, the bonding-curve account, sent once more if the "
                  "node does not answer in time, with the slot it was read at. If no answer comes, it shows the "
                  "last read of that token from the past 10 minutes with its time, or says the read is unavailable.",
        run_check="Check one token yourself on the page {page}: paste the address of a token that just graduated. "
                  "From a clean copy, without a key:",
        # LT2 (9.12.): shown only when the store has what the sentence talks about
        sol_creator="The creator wallet of a pump.fun token is read from its bonding-curve account, 100 tokens per "
                    "call. A wallet is checked to be an ordinary wallet before it is listed. The creator was read "
                    "for {n} graduations so far.",
        sol_creator_known=" A creator wallet is known for {k} of them.",
        sol_migr="pump.fun migrations per day are counted on Solana; for the sample days ({d}) every migration was "
                 "read ({n}) to check how many graduations we found.",
        sol_migr_days="pump.fun migrations per day are counted on Solana to check how many graduations we found.",
        run_h="For the judges",
        run_p="Run the tracker's offline tests from a clean copy (Python 3.10 or newer, standard library only, no key):",
        run_more="Every other step (local pages, sample data, your own key) is in the README on GitHub.",
        # LT2 (9.12.): the judges' material of Graduation Survival 2, shown only with summary()["lt2"]
        jd_data="The tracker's numbers as data (the numbers the pages show, each with its n; search engines do not "
                "index these two files):",
        jd_src="The prices and market caps behind both files: CoinGecko on-chain API (GeckoTerminal).",
        jd_repro="Reproduce the counts behind the tables on your own sample (the README's step 2 builds it, step 6 "
                 "has the full line). The command only reads the database:",
        jd_repro_note="The site's database is not in the repository, so your counts are those of the sample day.",
        jd_pump="pump.fun is {p} of the sample ({n} of {m} graduations).",
        jd_gap="letsbonk and bags: only a few found so far. That is a gap in our discovery, not a finding about "
               "those launchpads.",
        jm_h="The method in plain words",
        jm_dead="Dead: from the first moment the price is at or below a tenth of the graduation price, or (after the "
                "first day) less than 500 dollars was traded in a day, or the pool is gone. Dead is final. After the "
                "first week we look once a day, up to 90 days.",
        jm_rug="Rug in the first 6 hours: the price fell 80% or more within 5 minutes and never came back to half of "
               "the level before the fall. Read from minute candles; a graduation younger than 6 hours is not "
               "counted yet.",
        jm_creator="Creator, by source: the wallet CoinGecko names as the one that launched the token; where it "
                   "names none, the creator wallet written in the token's pump.fun curve account on Solana (the "
                   "wallet that receives the creator fees, which can change). The token check says which of the two "
                   "it shows. An account that belongs to a program is never shown as a person's wallet. Earlier "
                   "graduations of a wallet are a lower bound: we only see the ones that graduated while we tracked.",
        jm_entry="Each graduation counts from when we first saw it. One we found three weeks after it graduated says "
                 "nothing about its first three weeks, so it joins the count at that age and not before. One that "
                 "was already dead when we found it is left out.",
        jm_found="Why the numbers the tracker marks “as found” are too high: they count every graduation from its "
                 "start, also the ones we found weeks later, and by then many dead graduations were gone from the "
                 "list we read, so mostly survivors were left to find. No tile or table on this page uses them; "
                 "where a chart draws them, it is a grey line marked as too high.",
        jm_more="Method and data on the tracker",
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
              "Pitanje na koje odgovara: koliko je tih tokena još živo nakon 1 sata, 1 dana i 7 dana (30, 60 i "
              "90 dana još se skuplja), kako umiru i tko ih ponovno lansira.",
              "Kako: svako bondanje koje nađemo pratimo satnim svijećama do 7. dana i dnevnim svijećama do 90. dana, "
              "zajedno s mrtvima, a brojke se ponovno računaju svakih 10 minuta."),
        b_live="Otvori tracker", b_repo="Javni GitHub repo", b_hack="Stranica hackathona", b_check="Provjeri token",
        b_video="Pogledaj demo (do 3 min)",
        hl="Od 100 bondanja koja smo pratili 7 dana, {a} doživjelo je rug u prvih 6 sati, {b} umrlo je polako, a {c} "
           "se još trguje nakon 7 dana (n = {n}, bondanja viđena od početka).",
        hl_wait="Rugovi u prvih 6 sati, spore smrti i preživljavanje do 7 dana: skupljamo. Brojke se pojavljuju ovdje "
                "čim dovoljno bondanja bude staro 7 dana.",
        hl_why="Zašto se broj živih nakon 7 dana malo razlikuje na ovoj stranici",
        ix_h="Kriteriji ocjenjivanja na ovoj stranici:", ix_use="Korisnost", ix_cg="CoinGecko podaci", ix_sol="Solana",
        ix_exec="Izvedba", ix_design="Dizajn i demo",
        src="Izvor:", src_hour="CoinGecko onchain OHLCV (GeckoTerminal), satne svijeće",
        src_day="CoinGecko onchain OHLCV (GeckoTerminal), dnevne svijeće",
        src_curve="CoinGecko onchain OHLCV (GeckoTerminal), satne i dnevne svijeće",
        src_min="CoinGecko onchain OHLCV (GeckoTerminal), minutne svijeće",
        src_where="CoinGecko onchain OHLCV i podaci poola (GeckoTerminal)",
        src_cr="CoinGecko onchain podaci o tokenu i račun krivulje tokena na Solani",
        bl="Živ, ali ispod cijene pri bondanju? Nakon {age}, od {n} bondanja viđenih od početka i dovoljno starih: "
           "{a} na cijeni pri bondanju ili iznad nje, {b} živo ispod nje, {c} mrtvo.",
        bl_more="1, 3 i 7 dana na trackeru",
        bl_why="Broj živih nakon 7 dana malo se razlikuje među dijelovima ove stranice jer svaki počiva na svojoj "
               "skupini: podjela na rug i sporu smrt uzima bondanja kojima je prvih 6 sati pročitano u minutama, ova "
               "rečenica izostavlja token koji je živ, ali nema cijenu točno u toj dobi, a krivulja preživljavanja "
               "svako bondanje broji od trenutka kad smo ga prvi put vidjeli.",
        num_h="Brojke uživo", num_src="Iz trackerove baze, izračunato {t}.",
        n_tracked="praćenih bondanja", n_since="od {a}", n_24="živo nakon 24 h", n_7="živo nakon 7 dana",
        n_of="od {n} bondanja od {a} do {b}",
        hz_h="Preživljavanje po dobi", hz_age="Dob", hz_alive="Još živo", hz_n="Još praćeno (n)",
        hz_note="Udio svih {n} praćenih bondanja koji je još živ u svakoj dobi. n je koliko smo tokena pratili toliko "
                "dugo.",
        lp_h="Po launchpadu", lp="Launchpad", lp_n="Bondanja (n)", small="mali uzorak",
        lp_n2="Nađena bondanja", lp_note="Svaki udio broji bondanja od dobi u kojoj smo ih prvi put vidjeli; n uz njega "
                                         "je koliko ih je bilo dovoljno staro.",
        new_h="Najnovija bondanja", tok="Token", age="Dob", st="Stanje", alive="živ", dead="mrtav nakon {h}",
        refreshed="Podaci zadnji put osvježeni {t}.",
        ld_h="Najprije odgovori",
        ld_1="živo nakon 1 dana", ld_7="živo nakon 7 dana", ld_30="živo nakon 30 dana",
        ld_rug="doživjelo rug u prvih 6 sati", ld_cr="od novčanika koji je već imao bondanje",
        ld_fill="podaci se pune", ld_young="još nema dovoljno tokena te starosti", ld_eta="prva vrijednost oko {d}",
        ld_about="oko {p}", ld_since="bondanja od {a}", ld_all="sva praćena bondanja",
        ld_later="pronađena kasnije, brojana od dana kad smo ih pronašli",
        ld_rug_n="{k} od {n} izmjerenih bondanja starih barem 6 sati",
        ld_cr_n="{k} od {n} bondanja s poznatim kreatorom",
        ld_known="poznato za {x} od {y}",
        ld_read="kreator pročitan za {x} od {y}",
        ld_line="pump.fun bondanja od {a} ({n}; letsbonk i bags: zasad ih je pronađeno samo nekoliko).",
        ld_line_all="Bondanja od {a} ({n}).",
        ld_entry="Svako bondanje brojimo od trenutka kad smo ga prvi put vidjeli.",
        fg_curve="Koliko ih je još živo", fg_rugs="Rug ili spora smrt",
        fg_where="Pri kojoj tržišnoj vrijednosti umiru", fg_creators="Lansiraju li isti novčanici ponovno",
        fg_more="Cijeli graf i tablica",
        try_h="Provjeri jedan token",
        try_p="Zalijepi adresu tokena: vidiš je li bondao, je li još živ, tko ga je lansirao i je li doživio rug u "
              "prvih 6 sati.",
        hz_band="Raspon", hz_n2="Dovoljno stari za brojanje (n)",
        hz_note2="Udio bondanja koji je još živ u svakoj dobi; svako bondanje brojimo od trenutka kad smo ga prvi put "
                 "vidjeli. n je koliko je bondanja dovoljno staro za tu dob. Nakon 7 dana: bondanja koja smo pronašli "
                 "kasnije, brojana od dana kad smo ih pronašli.",
        lp_few="zasad premalo",
        empty="Podaci se skupljaju. Brojke će se pojaviti ovdje čim tracker isprati prva bondanja.",
        computing="Brojke se računaju. Osvježi stranicu za minutu.",
        cg_h="Kako se koristi CoinGecko API",
        cg_p="CoinGeckov on-chain API je izvor podataka za svaku brojku preživljavanja. Svaki redak je jedan posao "
             "trackera; pozive broji sam tracker, jedan po poslanom zahtjevu.",
        cg_ep="Endpointi", cg_drives="Što pokreće (stranica)", cg_calls="Poziva",
        cg_none="Još nema zabilježenih poziva.",
        cg_off_since=" (prikupljanje stoji od {d})",
        cg_in_rows="uračunato u retke iznad",
        cg_total="Zbroj poziva u ovoj tablici",
        cg_more="Pozivi po danu i po poslu: kartica za suce",
        cg_all="Sve MemeSonar stranice na CoinGecko podacima", all_numbers="Sve brojke na trackeru",
        sol_h="Kako se koristi Solana",
        sol_direct="Čitano izravno sa Solane (JSON-RPC samo za čitanje, bez novčanika, bez potpisa):",
        sol_auth="mint i freeze ovlast tokena: {a} od {p} poolova u bazi.",
        sol_auth_on="{k} od tih {a} još je imalo postavljenu mint ili freeze ovlast.",
        sol_pools="U bazi je više poolova nego što tracker broji bondanja: token se broji jednom, po prvom poolu, i "
                  "samo s putanjom cijene i početnom tržišnom vrijednošću koja odgovara bondanju.",
        sol_hold="udio najvećih računa: {r} poolova.",
        sol_hold_none="udio najvećih računa: zasad nijedan pool nema to čitanje sa Solana čvora (javni čvor ga "
                      "ograničava).",
        sol_fb="prvih {k} kupaca bondanja, pročitanih iz povijesti transakcija samog poola na Solani: dosad "
               "{n} bondanja.",
        sol_fb_more="Vidi Novčanike",
        sol_none="Zasad nijedan pool u bazi nema podatak pročitan izravno sa Solane ({p} poolova u bazi).",
        sol_cg="Solana podaci koji stižu kroz CoinGeckov on-chain API:",
        sol_cg_items=("svaki pool, cijena, svijeća i trade iza brojki preživljavanja gore",
                      "udio najvećih holdera za {c} poolova, kad je Solana čvor odbio to čitanje"),
        sol_note="Brojke preživljavanja dolaze iz CoinGeckova on-chain API-ja, ne iz izravnog čitanja Solane. Tracker "
                 "samo čita podatke s lanca: bez spajanja novčanika, bez transakcija.",
        sol_code="Kod trackera na GitHubu",
        sol_check="Provjera tokena čita Solanu uživo za token koji provjeravaš: jedan zahtjev samo za čitanje, za "
                  "mint, pool bondanja i, kod pump.fun tokena, račun bonding krivulje, poslan još jednom ako čvor ne "
                  "odgovori na vrijeme, uz slot u kojem je pročitano. Ako odgovor ne stigne, prikazuje zadnje "
                  "čitanje tog tokena iz proteklih 10 minuta s vremenom čitanja ili kaže da čitanje nije dostupno.",
        run_check="Provjeri jedan token sam na stranici {page}: zalijepi adresu tokena koji je upravo bondao. Iz "
                  "čiste kopije, bez ključa:",
        sol_creator="Novčanik kreatora pump.fun tokena čita se s računa njegove bonding krivulje, 100 tokena po "
                    "pozivu. Prije prikaza provjerava se da je novčanik običan novčanik. Kreator je dosad pročitan "
                    "za {n} bondanja.",
        sol_creator_known=" Novčanik kreatora poznat je za {k} od njih.",
        sol_migr="pump.fun migracije po danu broje se na Solani; za uzorkovane dane ({d}) pročitana je svaka "
                 "migracija ({n}) da se provjeri koliko smo bondanja pronašli.",
        sol_migr_days="pump.fun migracije po danu broje se na Solani da se provjeri koliko smo bondanja pronašli.",
        run_h="Za suce",
        run_p="Pokreni offline testove trackera iz čiste kopije (Python 3.10 ili noviji, samo standardna biblioteka, "
              "bez ključa):",
        run_more="Svi ostali koraci (lokalne stranice, uzorak podataka, vlastiti ključ) su u README-u na GitHubu.",
        jd_data="Brojke trackera kao podaci (brojke koje stranice prikazuju, svaka sa svojim n; tražilice ove dvije "
                "datoteke ne indeksiraju):",
        jd_src="Cijene i tržišne kapitalizacije iza obje datoteke: CoinGecko on-chain API (GeckoTerminal).",
        jd_repro="Ponovi brojanje iza tablica na vlastitom uzorku (korak 2 u README-u ga gradi, u koraku 6 je cijeli "
                 "redak). Naredba samo čita bazu:",
        jd_repro_note="Baza same stranice nije u repozitoriju, pa su tvoje brojke one za dan iz uzorka.",
        jd_pump="pump.fun čini {p} uzorka ({n} od {m} bondanja).",
        jd_gap="letsbonk i bags: zasad ih je pronađeno samo nekoliko. To je rupa u našem pronalaženju, a ne nalaz o "
               "tim launchpadima.",
        jm_h="Metoda jednostavnim riječima",
        jm_dead="Mrtav: od prvog trenutka kad je cijena na desetini cijene pri bondanju ili niže, ili se (nakon "
                "prvog dana) u danu trgovalo za manje od 500 dolara, ili poola više nema. Mrtav ostaje mrtav. Nakon "
                "prvog tjedna gledamo jednom dnevno, do 90 dana.",
        jm_rug="Rug u prvih 6 sati: cijena je pala 80 % ili više unutar 5 minuta i nikad se nije vratila na polovicu "
               "razine prije pada. Čita se iz minutnih svijeća; bondanje mlađe od 6 sati još se ne broji.",
        jm_creator="Kreator, prema izvoru: novčanik koji CoinGecko navodi kao onaj koji je lansirao token; gdje ga "
                   "ne navodi, novčanik kreatora upisan u računu pump.fun krivulje tog tokena na Solani (novčanik "
                   "koji prima naknade kreatora i može se promijeniti). Provjera tokena kaže koji od ta dva "
                   "prikazuje. Račun koji pripada programu nikad se ne prikazuje kao nečiji novčanik. Ranija "
                   "bondanja novčanika su donja granica: vidimo samo ona koja su bondala dok smo pratili.",
        jm_entry="Svako bondanje broji se od trenutka kad smo ga prvi put vidjeli. Ono koje smo našli tri tjedna "
                 "nakon bondanja ne govori ništa o svoja prva tri tjedna, pa u brojanje ulazi u toj dobi, ne prije. "
                 "Ono koje je već bilo mrtvo kad smo ga našli izostavlja se.",
        jm_found="Zašto su brojke koje tracker označava „kako je nađeno” previsoke: broje svako bondanje od njegova "
                 "početka, i ona koja smo našli tjednima kasnije, a dotad su mnoga mrtva bondanja nestala s popisa "
                 "koji čitamo, pa su za pronaći ostala uglavnom preživjela. Nijedna pločica ni tablica na ovoj "
                 "stranici ne koristi te brojke; gdje ih graf crta, to je siva linija označena kao previsoka.",
        jm_more="Metoda i podaci na trackeru",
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
                 "/pools/{pool}/trades · /tokens/{token}/top_holders",
         "Finding each graduation, alive or dead now, the survival curves and table, “Latest graduations” and "
         "“First 30 minutes” (graduation survival page); the Graduation card on token pages; the largest-holder "
         "share where the Solana node refused that read"),
        ("hist", "/onchain/pools/megafilter (past hours, dead pools included) · /pools/{pool}/ohlcv/hour",
         "Past graduations with their hourly path, found later: older months keep mostly survivors, so each graduation "
         "counts from the day we found it (graduation survival page)"),
        ("deep_hist", "/pools/{pool}/ohlcv/minute · /pools/{pool}/trades (first 30 min)",
         "Minute candles of the first 6 hours and “First 30 minutes” for past graduations (graduation survival page)"),
        ("check", "/networks/solana/tokens/{token}/pools · /pools/{pool}/ohlcv/hour",
         "Token check (on request): the graduation pool of a token that is not in the sample yet and its path since "
         "graduation, at most two calls per check, none for a token already in the sample (token check page)"),
        # LT2 (9.12.): each of these rows appears only once the job has made calls (names as in the calls table)
        ("life", "/pools/{pool}/ohlcv/day",
         "Day candles after the first week: which graduations are still alive after 30, 60 and 90 days (graduation "
         "survival page, token check page)"),
        ("crash", "/pools/{pool}/ohlcv/minute (first 6 hours, read again)",
         "Minute candles of the first 6 hours, to find rugs: how many graduations were rugs in their first 6 hours, "
         "at which minute and at which market value (graduation survival page, token check page)"),
        ("creator", "/networks/solana/tokens/{token}/info",
         "Token info: the wallet that launched each token, to see which wallets launch again (graduation survival "
         "page, token check page)"),
        ("capture", "/onchain/pools/megafilter (past hours, read again later)",
         "The graduations list read again days later, to measure how many graduations it still lists (the coverage "
         "numbers on the graduation survival page)"),
        ("cohort", "/pools/{pool}/ohlcv/hour",
         "Hourly candles of every pump.fun graduation of 12 sample days found on Solana, so the ones we never saw "
         "alive are counted too (graduation survival page)"),
        ("dumpers", "/pools/{pool}/trades",
         "Trades around a rug: wallets that sold just before the crash in more than one token (graduation survival "
         "page)"),
        ("meta", "/key", "Pacing of the collection and the judges' card"),
    ],
    "hr": [
        ("live", "/onchain/pools/megafilter · /networks/solana/pools/multi · /pools/{pool}/ohlcv/hour, /minute · "
                 "/pools/{pool}/trades · /tokens/{token}/top_holders",
         "Pronalazak svakog bondanja, živ ili mrtav sada, krivulje i tablica preživljavanja, „Najnovija bondanja” i "
         "„Prvih 30 minuta” (stranica preživljavanja); kartica bondanja na stranicama tokena; udio najvećih "
         "holdera gdje je Solana čvor odbio to čitanje"),
        ("hist", "/onchain/pools/megafilter (prošli sati, i mrtvi poolovi) · /pools/{pool}/ohlcv/hour",
         "Prošla bondanja sa satnim putem, nađena kasnije: stariji mjeseci zadržavaju uglavnom preživjele, pa se "
         "svako bondanje broji od dana kad smo ga našli (stranica preživljavanja)"),
        ("deep_hist", "/pools/{pool}/ohlcv/minute · /pools/{pool}/trades (prvih 30 min)",
         "Minutne svijeće prvih 6 sati i „Prvih 30 minuta” za prošla bondanja (stranica preživljavanja)"),
        ("check", "/networks/solana/tokens/{token}/pools · /pools/{pool}/ohlcv/hour",
         "Provjera tokena (na zahtjev): pool bondanja tokena koji još nije u uzorku i njegov put od bondanja, najviše "
         "dva poziva po provjeri, nijedan za token koji je već u uzorku (stranica provjere tokena)"),
        ("life", "/pools/{pool}/ohlcv/day",
         "Dnevne svijeće nakon prvog tjedna: koja su bondanja još živa nakon 30, 60 i 90 dana (stranica "
         "preživljavanja, stranica provjere tokena)"),
        ("crash", "/pools/{pool}/ohlcv/minute (prvih 6 sati, ponovno čitanje)",
         "Minutne svijeće prvih 6 sati, za pronalazak rugova: koliko je bondanja doživjelo rug u prvih 6 sati, u "
         "kojoj minuti i pri kojoj tržišnoj vrijednosti (stranica preživljavanja, stranica provjere tokena)"),
        ("creator", "/networks/solana/tokens/{token}/info",
         "Podaci o tokenu: novčanik koji je lansirao svaki token, da se vidi koji novčanici lansiraju ponovno "
         "(stranica preživljavanja, stranica provjere tokena)"),
        ("capture", "/onchain/pools/megafilter (prošli sati, ponovno čitanje kasnije)",
         "Popis bondanja pročitan ponovno nakon nekoliko dana, da se izmjeri koliko bondanja još navodi (brojke "
         "pokrivenosti na stranici preživljavanja)"),
        ("cohort", "/pools/{pool}/ohlcv/hour",
         "Satne svijeće svakog pump.fun bondanja iz 12 uzorkovanih dana pronađenog na Solani, da se broje i ona koja "
         "nikad nismo vidjeli živa (stranica preživljavanja)"),
        ("dumpers", "/pools/{pool}/trades",
         "Tradeovi oko ruga: novčanici koji su prodali neposredno prije pada u više tokena (stranica "
         "preživljavanja)"),
        ("meta", "/key", "Tempo prikupljanja i kartica za suce"),
    ],
}
LT2_JOBS = ("life", "crash", "creator", "capture", "cohort", "dumpers")
# 14.12. (judge check): the reads stored next to the survival numbers, one row each. They shared one row that said
# "stored, not shown on any page (collection paused since 8 Dec)", while the holder counts and the trending list each
# have a row among the conditions on "What to do now" and the holder counts are collected again since 10.12.:
# (longtail/paused.py switch, endpoint, where it is used). Only a switch that is off adds "collection paused since".
STORED_ROWS = {
    "en": [("holders", "/tokens/{token}/holders_chart",
            "Holder counts over time: the holder-growth row among the conditions on “What to do now”"),
           ("trending", "/networks/solana/trending_pools",
            "CoinGecko's trending list: the trending row among the conditions on “What to do now”"),
           ("seconds", "/pools/{pool}/ohlcv/second",
            "Second candles of the first 15 minutes: stored, not shown on any page")],
    "hr": [("holders", "/tokens/{token}/holders_chart",
            "Broj holdera kroz vrijeme: redak o rastu broja holdera među uvjetima na stranici „Što sada”"),
           ("trending", "/networks/solana/trending_pools",
            "CoinGeckov popis trendova: redak o trendu među uvjetima na stranici „Što sada”"),
           ("seconds", "/pools/{pool}/ohlcv/second",
            "Sekundne svijeće prvih 15 minuta: spremljeno, ne prikazuje se ni na jednoj stranici")],
}
# the analysis' inventory row of the first buyers read from the chain: its source and how its text starts (the
# page takes the row from the cache ui/hkpages.load() returns and never reads the analysis module itself)
FB_CHAIN = ("solana", "first buyers from Solana's transaction history")

CSS = """<style>
.hk-btns{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 4px}.hk-btns a{display:inline-block;padding:10px 14px;
border-radius:12px;border:1px solid var(--line);font-weight:620;text-decoration:none;color:var(--fg);background:#fff}
.hk-btns a.p{background:var(--acc);border-color:var(--acc);color:#fff}
.hk-what{margin:6px 0 0;padding-left:18px}.hk-what li{margin:4px 0}
.hk-src{display:block;font-style:normal;font-size:12px;color:var(--mut);margin:2px 0 0;line-height:1.35}
.hk-hl .hk-src{margin-top:6px;font-size:11.5px}
.hk-ix{font-size:13.5px;color:var(--mut);margin:10px 0 0;line-height:1.6}.hk-ix a{font-weight:620}
.hk-tw tr.hk-sum td{font-weight:700;border-top:2px solid var(--line)}
.hk-bl{font-size:15px;margin:10px 0 4px;max-width:820px}.hk-bl a{font-weight:620;white-space:nowrap}
.hk-lede{font-size:clamp(17px,2.4vw,20px);font-weight:650;line-height:1.4;margin:8px 0 4px;max-width:820px}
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
.hk-hl5{grid-template-columns:repeat(5,minmax(0,1fr))}.hk-hl5 b{font-size:clamp(20px,3vw,28px);overflow-wrap:anywhere}
.hk-hl b.f{font-size:17px;color:var(--mut);font-weight:700;line-height:1.25}
.hk-fig{margin:4px 0 2px;max-width:780px;min-width:0}.hk-fig figure{margin:0}.hk-fig svg{display:block;max-width:100%;
height:auto;overflow:visible}.hk-more{font-size:14px;margin:2px 0 16px}.hk-more a{font-weight:620}
.hk-ex{font-size:14px;margin:0 0 14px}.hk-ex a{font-weight:620}
.hk-form input[type=text]{font-family:ui-monospace,Menlo,monospace;max-width:520px;flex:1 1 240px}
@media(max-width:900px){.hk-hl5{grid-template-columns:1fr 1fr}.hk-hl5 div:first-child{grid-column:1/-1}}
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


def _credit(lang):
    """14.12. (HK-PRIJAVA): the tracker's own source credit (ui/longtailpub.credit: "Data by CoinGecko API", linked)
    under a block of this page that shows its numbers; "" when it cannot be built (the block stands without it)."""
    try:
        return _lt().credit(lang)
    except Exception as e:  # noqa: BLE001
        print(f"hackathon: credit: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def _job_calls():
    """{job: calls} straight from the tracker's calls table, for the jobs usage() has no name for yet (it sums every
    job it does not know into one "other" entry). Read only; {} without a store or on any error."""
    try:
        LT = _lt()
        con = LT._ro()
        if con is None:
            return {}
        try:
            rows = LT._q(con, "SELECT job, SUM(n) FROM calls GROUP BY job")
        finally:
            con.close()
        return {r[0]: int(r[1] or 0) for r in rows if r[0]}
    except Exception as e:  # noqa: BLE001
        print(f"hackathon: pozivi po poslu: {type(e).__name__}: {e}"[:200], flush=True)
        return {}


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


def _paused_reads():
    """({switches of the stored reads that are off}, the date they were paused or None), from longtail/paused.py.
    When the switches cannot be read: all three off with that module's own date (the owner's decision of 8.12.)."""
    names = ("seconds", "holders", "trending")
    try:
        from longtail import paused
    except Exception:  # noqa: BLE001 - before that package is merged: no date
        return set(), None
    try:
        cfg = paused.config()
        off = {k for k in names if not (cfg.get("collect") or {}).get(k)}
        return off, ((cfg.get("paused_since") or getattr(paused, "SINCE", None)) if off else None)
    except Exception:  # noqa: BLE001
        return set(names), getattr(paused, "SINCE", None)


def _paused_since():
    """The date the stored reads were paused (package "disk", longtail/paused.py), or None when none is paused."""
    return _paused_reads()[1]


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


# ---------- LT2: reading summary()["lt2"] (every reader tolerates a missing or half-filled part) ------------------------

B58_RE = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")   # an address-like string: never on this page
FIGS = (("curve", "alive"), ("rugs", "rugs"))   # figure key, tracker anchor (9.12. HK-STRANICE: the two key charts;
# where they die and the creators are on the tracker, linked from "All numbers")
AGES = (("1", "1 h"), ("6", "6 h"), ("24", "24 h"), ("72", "3 d"), ("168", "7 d"))
LONG_AGES = (("720", "30 d"), ("1440", "60 d"), ("2160", "90 d"))


def _lt2_block(d):
    b = d.get("lt2") if isinstance(d, dict) else None
    return b if isinstance(b, dict) else None


def _isnum(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x


def _share(x):
    return x if _isnum(x) and 0 <= x <= 1 else None


def _dict(x):
    return x if isinstance(x, dict) else {}


def _min_n():
    return getattr(_lt(), "MIN_GROUP", 20)   # the tracker's own smallest group; never in a text


def _ripe_cp(c):
    """The survival at a checkpoint, or None while it is not ripe: the checkpoint's own `ripe` where it has one, else
    the tracker's rule on how many tokens are old enough. An unripe value is never shown, whatever the number says."""
    c = _dict(c)
    ripe = c["ripe"] if isinstance(c.get("ripe"), bool) else bool(_lt()._ripe(c.get("old")))
    return _share(c.get("s") if "s" in c else c.get("survival")) if ripe else None


def _band(lo, hi, lang):
    a = _pct(lo, lang).replace(" %", "").replace("%", "")
    return f"{a}-{_pct(hi, lang)}"


def _long_cp(c):
    """(share, lo, hi, n) of a 30/60/90-day checkpoint when it is ripe and its band holds it, else None."""
    c = _dict(c)
    v, lo, hi = _ripe_cp(c), _share(c.get("lo")), _share(c.get("hi"))
    if v is None or lo is None or hi is None or not lo <= v <= hi:
        return None
    return v, lo, hi, c.get("old")   # 9.12. (review N2): how many are old enough, never the "known" count


def _known(b, key, lang):
    cov = _dict(_dict(b.get("coverage")).get(key))
    if _isnum(cov.get("due")) and _isnum(cov.get("done")) and cov["due"] > 0:
        return T[lang][_known_key(key)].format(x=_num(cov["done"], lang), y=_num(cov["due"], lang))
    return T[lang]["ld_young"]


def _known_key(cov):
    return "ld_read" if cov == "creator" else "ld_known"


def _src(lang, key, b=None, cov=None):
    """9.12. (HK5): the source line under a number or a chart: "Source: CoinGecko onchain OHLCV (GeckoTerminal),
    hourly candles", with "known for X of Y" from the block's coverage when `cov` names a part that has it."""
    t = T[lang]
    out = f"{t['src']} {t[key]}"
    c = _dict(_dict(_dict(b).get("coverage")).get(cov)) if cov else {}
    if _isnum(c.get("due")) and _isnum(c.get("done")) and 0 <= c["done"] <= c["due"] and c["due"] > 0:
        out += " · " + t[_known_key(cov)].format(x=_num(c["done"], lang), y=_num(c["due"], lang))
    return out


TILE_SRC = (("src_hour", None), ("src_hour", None), ("src_day", "long"), ("src_min", "rug"), ("src_cr", "creator"))
FIG_SRC = {"curve": ("src_curve", None), "rugs": ("src_min", "rug"), "where": ("src_where", None),
           "creators": ("src_cr", "creator")}


def _lead(lang, d, now):
    """LT2: the five answers a judge looks for first, each with its n and window, from summary()["lt2"] only (the
    honest numbers: `curve.groups`, `rugs.share6h`, `creators`; never an `as_found` value). "" without that part."""
    b = _lt2_block(d)
    if not b:
        return ""
    t = T[lang]
    groups = _dict(_dict(b.get("curve")).get("groups"))
    cp = _dict(_dict(groups.get("all")).get("cp"))
    since = _dict(b.get("cohort")).get("since_ts")
    win = t["ld_since"].format(a=_date(since, lang)) if _isnum(since) and since > 0 else t["ld_all"]
    tiles = []   # (value, label, small, filled)
    for key, lab in (("24", "ld_1"), ("168", "ld_7")):
        c = _dict(cp.get(key))
        v = _ripe_cp(c)
        if v is None or not _isnum(c.get("old")):
            tiles.append((t["ld_fill"], t[lab], t["ld_young"], False))
        else:
            tiles.append((_pct(v, lang), t[lab], f"n = {_num(c['old'], lang)} · {win}", True))
    long30 = _long_cp(cp.get("720"))
    if long30:
        v, lo, hi, n = long30
        tiles.append((t["ld_about"].format(p=_pct(v, lang)), t["ld_30"],
                      f"({_band(lo, hi, lang)}) · n = {_num(n, lang)} · {t['ld_later']}", True))
    else:
        eta = _dict(_dict(b.get("curve")).get("eta_ts")).get("720")
        soon = _isnum(eta) and now < eta <= now + ETA_MAX_S   # a past date or one years away is no promise to show
        tiles.append((t["ld_fill"], t["ld_30"], t["ld_eta"].format(d=_date(eta, lang)) if soon else t["ld_young"],
                      False))
    s6 = _dict(_dict(b.get("rugs")).get("share6h"))
    n6, r6 = s6.get("n"), s6.get("rug")
    if _isnum(n6) and _isnum(r6) and n6 >= _min_n() and 0 <= r6 <= n6:
        p = _pct(r6 / n6, lang)
        tiles.append((t["ld_about"].format(p=p) if s6.get("about") else p, t["ld_rug"],
                      t["ld_rug_n"].format(k=_num(r6, lang), n=_num(n6, lang)) + " · " + win, True))
    else:
        tiles.append((t["ld_fill"], t["ld_rug"], _known(b, "rug", lang), False))
    cr = _dict(b.get("creators"))
    rs, k_cr = _share(cr.get("repeat_share")), cr.get("repeat_n")
    # 9.12. (review N1): the share is of the graduations seen live whose creator is known (the three groups), the
    # same denominator as the tracker's tile; creators.base.n also counts the ones whose creator is not known
    gs = [_dict(_dict(cr.get("groups")).get(k)).get("n") for k in ("first", "1to2", "3plus")]
    n_cr = sum(gs) if all(_isnum(g) for g in gs) else (
        int(round(k_cr / rs)) if _isnum(k_cr) and rs else None)
    if rs is not None and _isnum(n_cr) and _isnum(k_cr) and n_cr >= _min_n():
        tiles.append((_pct(rs, lang), t["ld_cr"],
                      t["ld_cr_n"].format(k=_num(k_cr, lang), n=_num(n_cr, lang)) + " · " + win, True))
    else:
        tiles.append((t["ld_fill"], t["ld_cr"], _known(b, "creator", lang), False))
    # 9.12. (HK5): each tile names its source; "known for X of Y" only on a filled tile (an empty one says it already)
    html = "".join(f"<div><b{'' if ok else ' class=f'}>{esc(v)}</b><span>{esc(k)}</span><small>{esc(sm)}</small>"
                   f"<em class=hk-src>{esc(_src(lang, key, b, cov if ok else None))}</em></div>"
                   for (v, k, sm, ok), (key, cov) in zip(tiles, TILE_SRC))
    out = [f"<h2 id=answers class=s>{esc(t['ld_h'])}</h2><div class=\"hk-hl hk-hl5\">{html}</div>"]
    if any(ok for _v, _k, _sm, ok in tiles):   # 14.12. (HK-PRIJAVA): the credit under the tiles once one has a number
        out.append(_credit(lang))
    first = _dict(b.get("window")).get("first_ts")
    small_n = getattr(_lt(), "SMALL_N", 100)
    n_pf = _dict(groups.get("pump.fun")).get("n")
    few = all((_dict(groups.get(lp)).get("n") or 0) < small_n for lp in ("letsbonk", "bags"))
    if _isnum(first) and first > 0:
        if few and _isnum(n_pf) and n_pf > 0:
            line = t["ld_line"].format(a=_date(first, lang), n=_num(n_pf, lang))
        elif _isnum(b.get("n")) and b["n"] > 0:
            line = t["ld_line_all"].format(a=_date(first, lang), n=_num(b["n"], lang))
        else:
            line = ""
        out.append(f"<p class=hk-note>{esc((line + ' ' + t['ld_entry']).strip())}</p>")
    out.append(_below_line(lang, b))
    return "".join(out)


def _below_line(lang, b):
    """9.12. (HK5): one sentence on alive above or below the graduation price, at the oldest age that is ripe (7 days,
    else 3, else 1), with the counts and the n they add up to (the tracker's own "below" part, read the same way as
    its chart), and a link to the tracker's chart of all three ages. "" while no age is ripe."""
    try:
        lt = _lt()
        cps = lt.below_cps(b)
        ages = lt.T2[lang]["bl_at"]
    except Exception:  # noqa: BLE001 - the answers stand without this sentence
        return ""
    ripe = [(i, c) for i, c in cps if c.get("ripe") is True and c["n"] >= _min_n() and i < len(ages)]
    if not ripe:
        return ""
    i, c = ripe[-1]
    t = T[lang]
    text = t["bl"].format(age=ages[i], n=_num(c["n"], lang), a=_num(c["above"], lang), b=_num(c["below"], lang),
                          c=_num(c["dead"], lang))
    # 14.12. (second round): id=why7, the headline's link points here (page(): only when this note is on the page)
    why = f"<p class=hk-note id=why7>{esc(t['bl_why'])}</p>" if c.get("h") == 168 else ""
    return (f"<p class=hk-bl>{esc(text)} {_a(TRACKER[lang] + '#below', t['bl_more'] + ' →')}</p>{why}"
            f"<p class=hk-src>{esc(_src(lang, 'src_hour'))}</p>")


def _figures(lang, d):
    """LT2: four compact charts from the tracker page's own figure(), each under its heading with a link to the full
    chart and table. Nothing for a chart that is not built, fails, is empty or holds an address-like string."""
    fn = getattr(_lt(), "figure", None)
    if not callable(fn) or not _lt2_block(d):
        return ""
    t, out = T[lang], []
    for key, anchor in FIGS:
        try:
            fig = fn(key, d, lang, compact=True)
        except Exception as e:  # noqa: BLE001 - a chart that fails is left out; the tiles and tables stay
            print(f"hackathon: graf {key}: {type(e).__name__}: {e}"[:200], flush=True)
            continue
        if not isinstance(fig, str) or not fig.strip():
            continue
        if B58_RE.search(fig):
            print(f"hackathon: graf {key}: izostavljen (adresa u grafu)", flush=True)
            continue
        sk, cov = FIG_SRC[key]
        out.append(f"<h3>{esc(t['fg_' + key])}</h3><div class=hk-fig>{fig}</div>"
                   f"<p class=hk-src>{esc(_src(lang, sk, _lt2_block(d), cov))}</p>"
                   f"<p class=hk-more>{_a(TRACKER[lang] + '#' + anchor, t['fg_more'] + ' →')}</p>")
    if out:   # 14.12. (HK-PRIJAVA): the credit under the charts
        out.append(_credit(lang))
    return "".join(out)


def _try(lang):
    """The token check's form (a POST to the check page; nothing typed is kept). "" without the check module."""
    try:
        from ui import ltcheck
        path, ct = ltcheck.PATHS[lang], ltcheck.T[lang]
        label, ph, btn, cap = ct["label"], ct["ph"], ct["btn"], int(ltcheck.MAX_INPUT)
    except Exception:  # noqa: BLE001 - the judges' page never breaks because of the check module
        return ""
    t = T[lang]
    return (f"<div id=hk-try><h3>{esc(t['try_h'])}</h3><p>{esc(t['try_p'])}</p>"
            f"<form class=hk-form method=post action=\"{esc(path)}\"><label for=hk-c>{esc(label)}</label>"
            f"<input id=hk-c type=text name=token maxlength={cap} autocomplete=off autocapitalize=off spellcheck=false "
            f"placeholder=\"{esc(ph)}\" required><button type=submit>{esc(btn)}</button></form>{_examples(lang)}</div>")


def _examples(lang):
    """9.12. (HK5): the one-click examples under the form ("A rug in the first 6 hours", "From a wallet with N earlier
    graduations"): real graduations the tracker picked, each link carrying only its kind (?example=rug), never an
    address; a link only for an example that exists. "" without any."""
    try:
        from ui import ltcheck
        links = ltcheck.example_links(lang)
    except Exception:  # noqa: BLE001 - the form stands without the examples
        return ""
    good = [(h, x) for h, x in links if isinstance(h, str) and "?example=" in h and not B58_RE.search(h + x)]
    if not good:
        return ""
    # rel=nofollow as on the check page's own example links: a crawler following them only reaches a noindex page
    return "<p class=hk-ex>" + " · ".join(f'<a href="{esc(h)}" rel=nofollow>{esc(x + " →")}</a>' for h, x in good) \
        + "</p>"


# ---------- sections --------------------------------------------------------------------------------------------------

def _headline(lang, d, why=False):
    """9.12. (HK5): the headline finding under the title: of 100 graduations followed for 7 days, how many were rugs in
    their first 6 hours, how many died slowly and how many still trade, with the n it rests on and no start date. Read
    from the tracker's own complete-cohort row (summary()["lt2"]["rugs"]["rows"], key "all": graduations seen from the
    start and at least 7 days old), never a sample number. While that row is smaller than the tracker's smallest
    group (or not whole): the collecting sentence. "" without the LT2 part (the page of before). why=True (14.12.,
    second round: the note on the 7-day counts, id=why7, is on the page): a short link to it under the sentence."""
    b = _lt2_block(d)
    if not b:
        return ""
    t = T[lang]
    rows = _dict(b.get("rugs")).get("rows")
    row = next((r for r in rows if isinstance(r, dict) and r.get("key") == "all"), None) if isinstance(rows, list) \
        else None
    v = [_dict(row).get(k) for k in ("rug", "slow", "alive", "n")]
    whole = all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in v)
    if not whole or sum(v[:3]) != v[3] or v[3] < _min_n():
        return f"<p class=hk-lede>{esc(t['hl_wait'])}</p>"
    a, s, c = _lt()._of100_parts(v[:3], lang)   # adds up to 100, as on the tracker
    link = f"<p class=hk-note>{_a('#why7', t['hl_why'] + ' ↓')}</p>" if why else ""
    return f"<p class=hk-lede>{esc(t['hl'].format(a=a, b=s, c=c, n=_num(v[3], lang)))}</p>{link}"


def _video_url():
    """The demo video's address from the settings, or "" when none is set or it is not a plain https address."""
    video = (os.environ.get("HACKATHON_VIDEO_URL") or "").strip()
    return video if re.fullmatch(r"https://[^\s\"'<>]{4,300}", video) else ""


def _what(lang, check=False):
    """The two buttons ("Open the tracker"; "Check a token", to the form on this page when it is there, else to the
    token check page itself; none without the check module), the links to the repository and the hackathon, then the
    three lines on who it is for."""
    t = T[lang]
    items = "".join(f"<li>{esc(s)}</li>" for s in t["what"])
    cp = None if check else _check_page(lang)
    to_check = "#hk-try" if check else (cp[0] if cp else None)
    video = _video_url()
    btns = (_a(TRACKER[lang], t["b_live"], "p") + (_a(to_check, t["b_check"], "p") if to_check else "")
            + (_a(video, t["b_video"], ext=True) if video else "")
            + _a(REPO_URL, t["b_repo"], ext=True) + _a(HACKATHON_URL, t["b_hack"], ext=True))
    return f"<div class=hk-btns>{btns}</div><ul class=hk-what>{items}</ul>"


def _index(lang, answers=False, form=False):
    """9.12. (HK5): a small index under the title: which part of this page answers which judging criterion (links to
    the sections on this page; a part that is not on the page is not linked)."""
    t = T[lang]
    items = [("#answers" if answers else "#numbers", t["ix_use"]), ("#coingecko", t["ix_cg"]), ("#solana", t["ix_sol"]),
             ("#judges", t["ix_exec"])] + ([("#hk-try", t["ix_design"])] if form else [])
    return f"<p class=hk-ix>{esc(t['ix_h'])} " + " · ".join(_a(h, x) for h, x in items) + "</p>"


def _numbers(lang, now, live=None):
    """Live numbers: the survival table, the launchpads and the freshest graduations. A value is shown only when it is
    ripe ("being filled" otherwise). With summary()["lt2"] the rows are the same honest numbers as the tiles above
    (each graduation counted from when we first saw it), with 30, 60 and 90 days and their range; without it the
    table and the three tiles of before."""
    t = T[lang]
    head = f"<h2 id=numbers class=s>{t['num_h']}</h2>"
    d, state = live if live is not None else _live()
    a = (d or {}).get("all") or {}
    if not d or not a.get("n"):
        msg = t["computing"] if state == "computing" else t["empty"]
        return head + f"<p class=hk-msg>{esc(msg)}</p>"
    b = _lt2_block(d)
    groups = _dict(_dict((b or {}).get("curve")).get("groups"))
    lt2_cp = _dict(_dict(groups.get("all")).get("cp"))
    use_lt2 = bool(lt2_cp)
    cp = a.get("cp") or {}
    n, first, last = a["n"], a.get("first_ts"), a.get("last_ts")
    out = [head]
    if not use_lt2:   # before LT2: the three tiles (the five tiles above take their place afterwards)
        of = t["n_of"].format(n=_num(n, lang), a=_date(first, lang), b=_date(last, lang)) if first and last else ""
        tiles = [(_num(n, lang), t["n_tracked"], t["n_since"].format(a=_date(first, lang)) if first else "", True)]
        for key, lab in (("24", "n_24"), ("168", "n_7")):
            c = cp.get(key) or {}
            v = _ripe_cp(c)
            if v is None:
                tiles.append((t["ld_fill"], t[lab], t["ld_young"], False))
            else:
                tiles.append((_pct(v, lang), t[lab], f"n = {_num(c.get('at_risk'), lang)} · {of}", True))
        out.append("<div class=hk-hl>" + "".join(
            f"<div><b{'' if ok else ' class=f'}>{esc(v)}</b><span>{esc(k)}</span><small>{esc(sm)}</small></div>"
            for v, k, sm, ok in tiles) + "</div>")
    out.append(f"<p class=hk-note>{esc(t['num_src'].format(t=_stamp(d.get('computed') or now)))} "
               f"{_a(CG_API_URL, CG_CREDIT, ext=True)}</p>")
    rows = []
    src = lt2_cp if use_lt2 else cp
    for key, lab in AGES:
        c = src.get(key)
        if not isinstance(c, dict):
            continue
        v = _ripe_cp(c)
        cnt = c.get("old") if use_lt2 else c.get("at_risk")
        lo, hi = _share(c.get("lo")), _share(c.get("hi"))   # 9.12. (review BR-3): the range the tracker shows
        band = (f"<td class=n>{esc(_band(lo, hi, lang)) if v is not None and lo is not None and hi is not None else ''}"
                f"</td>" if use_lt2 else "")
        rows.append(f"<tr><td>{lab}</td><td class=n>{_pct(v, lang) if v is not None else esc(t['ld_fill'])}</td>{band}"
                    f"<td class=n>{_num(cnt, lang)}</td></tr>")
    if use_lt2:
        for key, lab in LONG_AGES:
            c = _dict(lt2_cp.get(key))
            lc = _long_cp(c)
            if lc:
                v, lo, hi, cnt = lc
                rows.append(f"<tr><td>{lab}</td><td class=n>{esc(t['ld_about'].format(p=_pct(v, lang)))}</td>"
                            f"<td class=n>{esc(_band(lo, hi, lang))}</td><td class=n>{_num(cnt, lang)}</td></tr>")
            else:
                cnt = c.get("old")   # 9.12. (review N2): old enough, as the column says (the tracker's count)
                rows.append(f"<tr><td>{lab}</td><td class=n>{esc(t['ld_fill'])}</td><td class=n></td>"
                            f"<td class=n>{_num(cnt, lang)}</td></tr>")
    if rows:
        band_h = f"<th class=n>{t['hz_band']}</th>" if use_lt2 else ""
        note = t["hz_note2"] if use_lt2 else t["hz_note"].format(n=_num(n, lang))
        out.append(f"<h3>{t['hz_h']}</h3>" + _tw(f"<table><tr><th>{t['hz_age']}</th><th class=n>{t['hz_alive']}</th>"
                                                f"{band_h}<th class=n>{t['hz_n2' if use_lt2 else 'hz_n']}</th></tr>"
                                                f"{''.join(rows)}</table>")
                   + f"<p class=hk-note>{esc(note)}</p>")
    small_n = getattr(_lt(), "SMALL_N", 100)
    if use_lt2:   # the same groups as the tiles, so the launchpad rows cannot disagree with them
        lps = {lp: {"n": _dict(g).get("n") or 0, "cp": _dict(_dict(g).get("cp")), "small": _dict(g).get("small")}
               for lp, g in groups.items() if lp != "all" and isinstance(g, dict)}
    else:
        lps = {lp: g for lp, g in (d.get("launchpads") or {}).items() if g}
    lrows = []
    for lp, g in sorted(lps.items(), key=lambda x: -(x[1].get("n") or 0)):
        gcp = g.get("cp") or {}
        tag = f"<span class=hk-tag>{t['small']}</span>" if (g.get("n") or 0) < small_n or g.get("small") is True else ""
        cells = ""
        for key in ("24", "168"):
            v = _ripe_cp(gcp.get(key))
            old = _dict(gcp.get(key)).get("old")
            # 9.12. (review UX-F3): on the LT2 path each share carries its own n (graduations old enough, seen from
            # the age we found them), so it is not read as a share of every graduation found
            nn = f" · n = {_num(old, lang)}" if use_lt2 and v is not None and _isnum(old) else ""
            cells += f"<td class=n>{_pct(v, lang) + nn if v is not None else esc(t['lp_few'])}</td>"
        lrows.append(f"<tr><td>{esc(lp)}{tag}</td><td class=n>{_num(g.get('n'), lang)}</td>{cells}</tr>")
    if lrows:
        out.append(f"<h3>{t['lp_h']}</h3>" + _tw(f"<table><tr><th>{t['lp']}</th>"
                                                f"<th class=n>{t['lp_n2' if use_lt2 else 'lp_n']}</th>"
                                                f"<th class=n>{t['n_24']}</th><th class=n>{t['n_7']}</th></tr>"
                                                f"{''.join(lrows)}</table>")
                   + (f"<p class=hk-note>{esc(t['lp_note'])}</p>" if use_lt2 else ""))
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


def _coingecko(lang, more=False):
    """The calls table. more: the link to the cluster's CoinGecko page (/hackathon/coingecko) under it."""
    t = T[lang]
    head = f"<h2 id=coingecko class=s>{t['cg_h']}</h2><p class=hk-note>{esc(t['cg_p'])}</p>"
    u = _usage() or {}
    jobs = dict(u.get("jobs") or {})
    direct = _job_calls()
    for job in LT2_JOBS:   # LT2: new job names, counted where usage() does not list them by name
        if not jobs.get(job) and direct.get(job):
            jobs[job] = direct[job]
    rows, total = [], 0
    for job, eps, drives in JOB_ROWS[lang]:
        n = jobs.get(job)
        if not n:
            continue
        total += n if _isnum(n) else 0
        rows.append(f"<tr><td class=hk-ep><code>{esc(eps)}</code></td><td>{esc(drives)}</td>"
                    f"<td class=n>{_num(n, lang)}</td></tr>")
    if rows:
        off, since = _paused_reads()
        for sw, ep, what in STORED_ROWS[lang]:
            note = t["cg_off_since"].format(d=_date_iso(since, lang)) if sw in off and since else ""
            rows.append(f"<tr><td class=hk-ep><code>{esc(ep)}</code></td><td>{esc(what + note)}</td>"
                        f"<td class=n>{esc(t['cg_in_rows'])}</td></tr>")
        # 9.12. (HK5): the sum of exactly the rows above, so a judge can add them up and get the same number
        rows.append(f"<tr class=hk-sum><td colspan=2>{esc(t['cg_total'])}</td><td class=n>{_num(total, lang)}</td></tr>")
        days = [day for day, _x in (u.get("days") or [])]
        span = f" ({days[0]} – {days[-1]}, UTC)" if days else ""
        table = _tw(f"<table><tr><th>{t['cg_ep']}</th><th>{t['cg_drives']}</th><th class=n>{t['cg_calls']}{span}"
                    f"</th></tr>{''.join(rows)}</table>")
    else:
        table = f"<p class=hk-msg>{esc(t['cg_none'])}</p>"
    attr = (f"<p class=hk-attr>{_a(CG_API_URL, CG_CREDIT, ext=True)} · "
            f"{_a(GT_URL, 'GeckoTerminal', ext=True)} · {_a(API_CARD, t['cg_more'])}</p>")
    if more:   # 9.12. (HK-STRANICE)
        attr += f"<p class=hk-more>{_a(CG_PAGE[lang], t['cg_all'] + ' →')}</p>"
    return head + table + attr


def _date_iso(s, lang):
    try:
        return _date(time.mktime(time.strptime(str(s), "%Y-%m-%d")) - time.timezone, lang)
    except (ValueError, OverflowError):
        return esc(str(s))


def _solana_lt2(lang, b):
    """LT2: what else is read straight from Solana, each sentence only when summary()["lt2"] shows that it happened:
    creators read from the curve accounts (`coverage.creator.done`), migrations counted on-chain (a month whose
    coverage comes from a chain count, or sample days in `cohort`)."""
    b = b if isinstance(b, dict) else {}
    t, out = T[lang], []
    done = _dict(_dict(b.get("coverage")).get("creator")).get("done")
    if _isnum(done) and done > 0:
        known = _dict(b.get("creators")).get("n_known")   # the tracker's own count ("whose creator we know")
        out.append(t["sol_creator"].format(n=_num(done, lang))
                   + (t["sol_creator_known"].format(k=_num(known, lang)) if _isnum(known) and 0 < known <= done
                      else ""))
    co = _dict(b.get("cohort"))
    days, n_chain = co.get("chain_days"), co.get("chain_n")
    months = b.get("months") if isinstance(b.get("months"), list) else []
    counted = any(_dict(m).get("coverage_src") in ("migr", "onchain") and _isnum(_dict(m).get("coverage"))
                  for m in months)
    if _isnum(days) and days > 0 and _isnum(n_chain) and n_chain > 0:
        out.append(t["sol_migr"].format(d=_num(days, lang), n=_num(n_chain, lang)))
    elif counted:
        out.append(t["sol_migr_days"])
    return out


def _first_buyers_line(lang, an):
    """14.12. (judge check): the first buyers read from the pool's own transaction history on Solana: how many
    graduations have them from that source (the analysis' inventory row; the first buyers of the other graduations
    come from CoinGecko's trades and are not counted here), with a link to the Wallets page. "" without the row."""
    an = _dict(an)
    k = _dict(an.get("wallets_basis")).get("first_n")
    n = None
    for row in (an.get("inventory") if isinstance(an.get("inventory"), list) else []):
        row = _dict(row)
        if row.get("source") == FB_CHAIN[0] and str(row.get("what") or "").startswith(FB_CHAIN[1]):
            n = row.get("rows")
    if not (_isnum(n) and n > 0 and _isnum(k) and k > 0):
        return ""
    t = T[lang]
    try:
        from ui import hkpages
        link = " " + _a(hkpages.path_of("wallets", lang), t["sol_fb_more"] + " →")
    except Exception:  # noqa: BLE001 - the sentence stands without the link
        link = ""
    return esc(t["sol_fb"].format(k=_num(k, lang), n=_num(n, lang))) + link


def _solana(lang, b=None, an=None):
    t = T[lang]
    out = [f"<h2 id=solana class=s>{t['sol_h']}</h2>"]
    try:
        c = solana_counts()
    except Exception as e:  # noqa: BLE001
        print(f"hackathon: solana: {type(e).__name__}: {e}"[:200], flush=True)
        c = None
    c = c or {"pools": 0, "auth": 0, "auth_on": 0, "rpc_holders": 0, "cg_holders": 0}
    p = _num(c["pools"], lang)
    fb = _first_buyers_line(lang, an)   # already escaped, with its link
    if c["auth"] or c["rpc_holders"]:
        items = [t["sol_auth"].format(a=_num(c["auth"], lang), p=p)]
        if c["auth"]:
            items[0] += " " + t["sol_auth_on"].format(k=_num(c["auth_on"], lang), a=_num(c["auth"], lang))
        items[0] += " " + t["sol_pools"]
        items.append(t["sol_hold"].format(r=_num(c["rpc_holders"], lang)) if c["rpc_holders"] else t["sol_hold_none"])
        out.append(f"<p>{esc(t['sol_direct'])}</p><ul>" + (f"<li>{fb}</li>" if fb else "")
                   + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>")
    elif fb:
        out.append(f"<p>{esc(t['sol_direct'])}</p><ul><li>{fb}</li></ul>")
    else:
        out.append(f"<p>{esc(t['sol_none'].format(p=p))}</p>")
    cg = [t["sol_cg_items"][0]]
    if c["cg_holders"]:
        cg.append(t["sol_cg_items"][1].format(c=_num(c["cg_holders"], lang)))
    out.append(f"<p>{esc(t['sol_cg'])}</p><ul>" + "".join(f"<li>{esc(x)}</li>" for x in cg) + "</ul>")
    ck = _check_page(lang)
    if ck:
        out.append(f"<p>{esc(t['sol_check'])} {_a(ck[0], ck[1])} · <code>{esc(CHECK_CMD)}</code></p>")
    extra = _solana_lt2(lang, b)
    if extra:
        out.append("<ul>" + "".join(f"<li>{esc(x)}</li>" for x in extra) + "</ul>")
    out.append(f"<p class=hk-note>{esc(t['sol_note'])} {_a(CODE_URL, t['sol_code'], ext=True)}.</p>")
    return "".join(out)


DATA_FILES = (("data.json", "/graduation-survival/data.json"),
              ("survival.csv", "/graduation-survival/survival.csv"))   # served noindex by the tracker
COUNTS_CMD = "python3 -m longtail.lt2 --counts"


def _lt2_mod():
    """longtail.lt2 (the analysis of Graduation Survival 2), or None while it is not in the tree."""
    try:
        return importlib.import_module("longtail.lt2")   # the same way longtail/check.py reaches it
    except Exception:  # noqa: BLE001 - the page never breaks because a module is missing or broken
        return None


def _offers(mod, *names):
    return all(callable(getattr(mod, n, None)) for n in names)


def _pump_share(d):
    """(share, pump.fun graduations, all graduations, the others are few): how much of the sample is pump.fun, from
    the same groups as the tiles. None when it cannot be read."""
    groups = _dict(_dict(_dict(_lt2_block(d)).get("curve")).get("groups"))
    ns = {lp: _dict(g).get("n") for lp, g in groups.items() if lp != "all"}
    ns = {lp: int(n) for lp, n in ns.items() if _isnum(n) and n > 0}
    total, pump = sum(ns.values()), ns.get("pump.fun")
    if not total or not pump:
        return None
    small = getattr(_lt(), "SMALL_N", 100)
    few = all(ns.get(lp, 0) < small for lp in ("letsbonk", "bags"))
    return pump / total, pump, total, few


def _pct1(x, lang):
    """A share with one decimal, rounded down, so 99.96 % never reads as 100 %."""
    s = "100" if x >= 1 else f"{math.floor(x * 1000) / 10:.1f}"
    return s + "%" if lang == "en" else s.replace(".", ",") + " %"


def _judges_lt2(lang, d):
    """LT2: the data files, the read-only counts command, how much of the sample is pump.fun and the method in plain
    words. Only with summary()["lt2"]; the two files and the command only when longtail.lt2 offers them."""
    t = T[lang]
    if _lt2_block(d) is None:
        return ""
    out, lt2 = [], _lt2_mod()
    if _offers(lt2, "counts", "main"):
        out.append(f"<p>{esc(t['jd_repro'])} <code>{esc(COUNTS_CMD)}</code> {esc(t['jd_repro_note'])}</p>")
    if _offers(lt2, "public_json", "survival_csv"):
        links = " · ".join(f'<a href="{href}" rel=nofollow>{esc(name)}</a>' for name, href in DATA_FILES)
        out.append(f"<p>{esc(t['jd_data'])} {links}. {esc(t['jd_src'])}</p>")   # the CSV has no comment line
    ps = _pump_share(d)
    if ps:
        line = t["jd_pump"].format(p=_pct1(ps[0], lang), n=_num(ps[1], lang), m=_num(ps[2], lang))
        out.append(f"<p>{esc(line + (' ' + t['jd_gap'] if ps[3] else ''))}</p>")
    items = "".join(f"<li>{esc(t[k])}</li>" for k in ("jm_dead", "jm_rug", "jm_creator", "jm_entry", "jm_found"))
    out.append(f"<h3>{t['jm_h']}</h3><ul>{items}</ul>"
               f"<p class=hk-more>{_a(TRACKER[lang] + '#method', t['jm_more'] + ' →')}</p>")
    return "".join(out)


def _judges(lang, d=None):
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
    video = _video_url()
    if video:
        extra.append(f"<li>{esc(t['video'])}: {_a(video, video, ext=True)}</li>")
    track = (os.environ.get("HACKATHON_TRACK") or "").strip()
    if track:
        extra.append(f"<li>{esc(t['track'])}: {esc(track[:120])}</li>")
    if extra:
        out.append("<ul>" + "".join(extra) + "</ul>")
    try:
        out.append(_judges_lt2(lang, d))
    except Exception as e:  # noqa: BLE001 - the judges' lines of before stay whatever the new part does
        print(f"hackathon: {type(e).__name__}: {e}"[:200], flush=True)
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


def _cluster(lang, fn_name, *a):
    """9.12. (HK-STRANICE): one block of ui/hkpages (the analysis cache) on this page; "" when it fails."""
    try:
        from ui import hkpages
        return getattr(hkpages, fn_name)(lang, *a)
    except Exception as e:  # noqa: BLE001 - the judges' page never breaks because of the cluster pages
        print(f"hackathon: {fn_name}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def _analysis():
    try:
        from ui import hkpages
        return hkpages.load()
    except Exception as e:  # noqa: BLE001
        print(f"hackathon: analiza: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def _cluster_css():
    try:
        from ui import hkpages
        return hkpages.CSS   # the yellow boxes and the winner cards
    except Exception:  # noqa: BLE001
        return ""


def _bar(lang):
    try:
        from ui import hkbar
        return hkbar.bar(lang, "overview")
    except Exception:  # noqa: BLE001
        return ""


def page(lang="en", msg=None, readme=None, now=None):
    """The whole page (str). msg: one plain sentence above the form; readme: the rendered README (after the password).
    9.12. (HK-STRANICE): the cluster bar on top, then for a judge: 1) the main finding and the yellow boxes (short),
    2) the token check form, 3) three winners, 4) the five answers and the two key tracker charts with the live
    numbers, 5) the CoinGecko API block, then Solana, the judges' lines and the README (id=readme)."""
    from ui import public as P
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    now = now or time.time()
    live = _live()
    an = _analysis()
    lead = []   # LT2: the answers and the charts, each on its own (one may fail)
    for fn in (lambda: _lead(lang, live[0], now), lambda: _figures(lang, live[0])):
        try:
            lead.append(fn())
        except Exception as e:  # noqa: BLE001
            print(f"hackathon: {type(e).__name__}: {e}"[:200], flush=True)
    form = _try(lang)
    try:
        head = _headline(lang, live[0], why=" id=why7>" in "".join(lead))
    except Exception as e:  # noqa: BLE001 - the title stands without the headline
        print(f"hackathon: {type(e).__name__}: {e}"[:200], flush=True)
        head = ""
    parts = [CSS, _cluster_css(), _bar(lang), f"<section class=ph1><h1>{esc(t['h1'])}</h1>{head}{_what(lang, check=bool(form))}"
                              f"{_index(lang, answers=any(lead), form=bool(form))}</section>"]
    parts.append(_cluster(lang, "overview_finding", an))
    parts.append(form)
    parts.append(_cluster(lang, "overview_winners", an))
    if any(lead):
        parts.extend(lead)
        parts.append(f"<p class=hk-more>{_a(TRACKER[lang], t['all_numbers'] + ' →')}</p>")
    for fn in (lambda: _numbers(lang, now, live), lambda: _coingecko(lang, more=True),
               lambda: _solana(lang, _lt2_block(live[0]), an), lambda: _judges(lang, live[0])):
        try:
            parts.append(fn())
        except Exception as e:  # noqa: BLE001 - one broken section never takes the page down
            print(f"hackathon: {type(e).__name__}: {e}"[:200], flush=True)
    parts.append(_readme_section(lang, msg, readme))
    parts.append(f"<p class=hk-note style='margin-top:18px'>{esc(t['disc'])}</p>")
    html = P._shell(lang, t["title"], t["desc"], PATHS["en"], PATHS["hr"], "".join(parts), noindex=True)
    # 9.12. (HK-STRANICE): every page of the cluster follows nothing (run_ui sends the same header)
    return html.replace('<meta name=robots content="noindex,follow">', '<meta name=robots content="noindex,nofollow">', 1)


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


README_CUT = "MemeSonar (the rest of this repository, not part of the entry)"   # README.md: the operator part starts here
OPERATOR_SECTIONS = ("Settings",)   # headings of the entry's part that only operators need (setting names)


def judges_part(text):
    """The part of README.md a judge reads on this page (9.12.): the entry above the line README_CUT (the rule just
    above it goes too), without the OPERATOR_SECTIONS (each up to the next heading of its level or higher). The full
    README stays on GitHub for operators. A file without that line is taken whole, minus those sections."""
    text = text.replace("\r\n", "\n")
    i = text.find(README_CUT)
    if i >= 0:
        text = re.sub(r"\n[ \t]*(?:---+|\*\*\*+|___+)[ \t]*\n\s*$", "\n", text[:i])
    out, skip, fence = [], None, False
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            fence = not fence
        m = None if fence else re.match(r"(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if m:
            level = len(m.group(1))
            if skip is not None and level <= skip:
                skip = None
            if skip is None and m.group(2).strip() in OPERATOR_SECTIONS:
                skip = level
        if skip is None:
            out.append(line)
    return "\n".join(out).rstrip() + "\n"


def readme_html():
    """The judges' part of the root README.md rendered (str), or None when the file is not there."""
    try:
        with open(README_PATH, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    return render_md(judges_part(text))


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
