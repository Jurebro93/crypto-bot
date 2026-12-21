"""The subpages of the Hackathon cluster (9.12.2026, HK-STRANICE; owner: "graduation, survival i hackathon page ...
jedno ... umreženo", "više tih podstranica na koje suci mogu kliknuti, otići i vidjeti konkretne podatke").

  /hackathon/what-to-do            /hr/hackathon/sto-sada          the yellow "what to do now" boxes and the rules
                                                                    behind them (n, interval, base rate, older vs newest)
  /hackathon/winners               /hr/hackathon/pobjednici        one card per winning token
  /hackathon/winners/<slug>        /hr/hackathon/pobjednici/<slug> the deep page of one winner (unknown slug: 404)
  /hackathon/wallets               /hr/hackathon/novcanici         wallets with public addresses, facts only
  /hackathon/coingecko             /hr/hackathon/coingecko         how the CoinGecko API is used, and the other pages
                                                                    built on CoinGecko / GeckoTerminal data
  /hackathon/analysis.json                                          the analysis cache as JSON (404 before it exists)

Data: only the analysis cache that longtail/hkanaliza.py (lane HK-ANALIZA) writes next to the tracker's database
(hkanaliza.json, contract v = 1). This module never computes anything and never opens a database; every field of the
dict is optional (missing, None or empty renders as "being measured" or is left out). Pages are pure functions
`render_*(lang, d)`; route() reads the cache once per change of the file.
Rules (owner, 9.12.): thresholds, market-cap levels and percentages are public, always as a past measurement with n,
never "buy", always with "Not financial advice"; "from the tool's recommendation (or the rule's entry) to the top" is
always shown with the price 24 h and 7 d after the entry; "tool's recommendation" only for one the tool recorded at
the time; wallet addresses only on these pages, as facts with an explorer link, no labels. noindex, nofollow (meta and
header), not in the sitemap. Works without JavaScript; tables scroll in their own box.
Credit (14.12., HK-PRIJAVA; the track's rule "Credit the data"): a block of numbers that come from CoinGecko data has
the tracker's credit line under it ("Data by CoinGecko API", a link, the same words in both languages): the boxes, the
tables of rules and of measured conditions, the winner cards, a winner's facts, the wallets table. Never under "being
measured".
"""
import calendar
import importlib
import json
import math
import os
import re
import threading
import time

from ui.html import esc

CACHE_NAME = "hkanaliza.json"
VERSION = 1
SUB = {   # key -> (EN path, HR path)
    "what": ("/hackathon/what-to-do", "/hr/hackathon/sto-sada"),
    "winners": ("/hackathon/winners", "/hr/hackathon/pobjednici"),
    "wallets": ("/hackathon/wallets", "/hr/hackathon/novcanici"),
    "coingecko": ("/hackathon/coingecko", "/hr/hackathon/coingecko"),
}
OVERVIEW = ("/hackathon", "/hr/hackathon")
WIN_PREFIX = {"en": "/hackathon/winners/", "hr": "/hr/hackathon/pobjednici/"}
JSON_PATH = "/hackathon/analysis.json"
SOLSCAN = "https://solscan.io/account/"
B58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
B58_IN = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")
MAX_ROWS = 200     # a table never grows past this many rows
MAX_TEXT = 600     # one text from the cache is cut here

_memo = {"key": None, "d": None, "json": None}
_memo_lock = threading.Lock()


# ---------- texts -----------------------------------------------------------------------------------------------------

T = {
    "en": dict(
        measuring="Being measured, back soon.",
        nfa="Not financial advice. These are past measurements, not a promise about the next token.",
        nfa_short="Not financial advice.",
        en_note="",   # the analysis' sentences are English already (only the Croatian pages say so)
        # what to do now
        what_title="What to do now: what past graduations say", what_h1="What to do now",
        what_desc="Rules measured on past graduations of pump.fun, letsbonk and bags tokens: entry, conditions, how often "
                  "it worked, with n, interval and the check on the newest data.",
        what_lead="Each box sums up rules that held on the newest data. Every number is a past measurement with its n, "
                  "never a trading signal.",
        what_more="What to do now →",
        # 14.12. (judge check): the headline under the title is the main finding; this section is the entry rules
        finding_h="Measured entry rules (past data)",
        finding_none="No rule held on the newest data yet; the measured rules are on the page \"What to do now\".",
        kind={"enter": "Entry", "avoid": "Avoid", "wait": "Wait", "before_bonding": "Before bonding"},
        rule_ref="The rule behind it ({n}) ↓",
        rules_h="The rules behind the boxes",
        rules_p="Every rule that was measured, the ones that held on the newest data first. Interval: 95 % (Wilson). "
                "Base rate: the same entry without the conditions.",
        c_entry="Entry", c_factors="Conditions (known before the entry)", c_outcome="Outcome", c_n="n",
        c_rate="How often", c_base="Base rate", c_split="Older months → newest", c_held="Held",
        c_top="Entry → top (median · p75)", c_after="Price 24 h · 7 d after entry (median)",
        yes="yes", no="no",
        tried="Rule combinations measured: {n}. Only rules that held on the newest data feed the boxes above; with "
              "this many tries, some rules look good by chance, which is why each one is checked on later months.",
        window="Graduations from {a} to {b} (n = {n}; launchpads: {lp}).",
        computed="Computed {t} UTC.",
        method_h="Method in plain words",
        inv_h="Data linked for this analysis", inv_src="Source", inv_what="What", inv_rows="Rows", inv_period="Period",
        social_h="Mentions before the entry (free data only)", social_tok="Token", social_n="Mentions before entry",
        social_rows="The winners on the Winners page, with their mentions before the entry:",
        bb_h="Before bonding",
        # 9.12. (integration, judge read): launches scored at launch (most never bond), each top group with its n
        bb_line="Measured on {n} pump.fun launches, each scored at its launch (most never bond; base rate {b}): AUC "
                "{auc}, share that bonded among the top 1 % {p1}, among the top 5 % {p5}.",
        # 9.12. (judges): what the model weighs is not a finding when the model is no better than chance
        bb_sig="What the model weighs:",
        bb_sig_none="What the model weighs (not findings: on its latest test it gave no reliable signal):",
        bb_dir={"more": "counted toward bonding", "less": "counted against bonding"},
        bb_h_none="Before bonding: no reliable signal yet",
        bb_none="On its latest test{span}, the model was no better than picking at random.",
        # 9.12. (review): an AUC of 0.55 or more ranks better than chance; then what failed is the top 1 %
        bb_none_top="On its latest test{span}, the launches it scored highest (its top 1 %) did not bond clearly more "
                    "often than all launches.",
        bb_span=" (pump.fun launches from {a} to {b})",
        # 9.12. (judges): what made no clear difference (lane HK-ANALIZA's "tested")
        # 14.12. (judge check): 6 of 16 rows under "What made no clear difference" had the verdict higher or lower
        tested_h="Other conditions we measured",
        tested_p="We also measured these conditions. They did not change the outcome clearly, or there were too few "
                 "tokens to say.",
        tested_p2="Where the verdict says higher or lower, the condition alone did make a measurable difference on the "
                  "older months; next to it, whether that held on the newest days.",
        c_cond="Condition", c_with="With the condition (older months)", c_all="All such tokens", c_verdict="Verdict",
        v_none="No clear difference", v_dir={"higher": "Higher", "lower": "Lower"},
        # 9.12. (review): an interval clear of the base, but under lane HK-ANALIZA's 1.2x (LIFT)
        v_small={"higher": "Slightly higher, but the difference is under the {lift}x needed for a finding",
                 "lower": "Slightly lower, but the difference is under the {lift}x needed for a finding"},
        v_held="held on the newest {nd} days", v_notheld="not confirmed on the newest {nd} days",
        v_few="Too few tokens with this condition to measure (largest n = {n}).",
        v_few_wo="Too few tokens without this condition to compare (n without = {n}).",
        src={"first buyers": "First buyers are known only for graduations from {a} to {b}",
             "holder counts": "Holder counts are known only for graduations from {a} to {b}",
             "sniper summaries": "Sniper summaries are known only for graduations from {a} to {b}",
             "CoinGecko trending": "CoinGecko's trending list was read only from {a} to {b}"},
        # 10.12. (Helius plan): with how many graduations, since the older months are read as a sample
        src_n={"first buyers": "First buyers are known only for {n} graduations from {a} to {b}",
               "holder counts": "Holder counts are known only for {n} graduations from {a} to {b}",
               "sniper summaries": "Sniper summaries are known only for {n} graduations from {a} to {b}"},
        src_paused="; collection paused since {d}",
        src_dex="Paid orders of past tokens are still being read ({n} tokens so far).",
        tested_line="{names} made no clear difference: {link}", tested_link="see what we measured →",
        tested_and=" and ", tested_more="{k} other {w}",
        coll_h="Still being collected",   # 14.12. (judge check): "from today" stood above dates of days ago
        coll_since="since {d}",
        # winners
        win_title="Winners: graduated tokens that went far", win_h1="Winners",
        win_desc="Graduated pump.fun, letsbonk and bags tokens that went far after the entry: why, how to spot the next "
                 "ones, the price 24 h and 7 d after the entry.",
        win_lead="Each card: from the tool's recommendation (or the rule's entry) to the top, always with the price 24 h "
                 "and 7 days after that entry, so no example reads like a sure win.",
        win_all="All winners →", win_teaser_h="Winners: tokens that went far after the entry",
        e_tool="tool's recommendation", e_rule="rule entry", e_tool_at="tool's recommendation, recorded {t}",
        entry_at="price taken {t}", rule_link="the rule →", lp_all="all launchpads",
        launched="graduated {d}", to_top="from the {e} to the top", h24="24 h after entry", d7="7 d after entry",
        top_gen={"tool": "tool's recommendation", "rule": "rule entry"},   # {e} of to_top
        now_x="today", open="Open →",
        x_of="{x} the entry price",
        # winner page
        w_title="{s}: why it went far and how to spot the next one",
        w_desc="The token {s} after graduation: entry, top, the price 24 h and 7 d after entry, timeline, first buyers "
               "and what similar tokens did.",
        w_facts="Facts", f_lp="Launchpad", f_grad="Graduated", f_fdv="Market value at graduation", f_entry="Entry",
        f_top="Top after the entry", f_after="Price after the entry", f_token="Token",
        w_why="Why it went far: what was known at the entry", w_spot="How to spot the next one", w_tl="Timeline",
        w_fb="First buyers and their earlier record",
        w_fb_note="Earlier record: tokens in our data this wallet bought first, how many of them reached 2× and how many "
                  "died. Facts from our data only; no wallet is labelled.",
        c_wallet="Wallet", c_time="Time (UTC)", c_prior="Earlier tokens", c_x2="Reached 2×", c_dead="Died",
        c_tracked="Followed by MemeSonar", c_side="Side", c_sol="SOL",
        w_tw="Wallets MemeSonar follows: their trades in this token", buy="buy", sell="sell",
        w_calls="Influencer calls", c_handle="Account", c_mcap="Market value at the call",
        w_ment="Mentions over time", c_ment="Mentions",
        # 9.12. (judge audit): the table's window, so a reason "a mention before the entry" never sits next to an
        # empty or later-only table
        ment_win="Mentions per hour from {a} to {b} UTC. The window starts at the earliest mention before the entry, "
                 "or a day before bonding if that is earlier, so every mention a reason counts is in it. Before the "
                 "entry ({e} UTC): {n}.",
        # 9.12. (judge audit): the first-buyer condition cannot be checked on a live token on our public pages
        # 10.12. (Helius plan): the token check now shows a graduation's first 10 buyers with their earlier record
        spot_fb="The first-buyer condition (a first buyer whose earlier tokens went 2x at least half the time) can be "
                "checked on a graduated token with the token check: it lists the token's first 10 buyers after "
                "graduation, once we have read them, each with how many earlier tokens it bought first and how many "
                "of those reached 2x. The Wallets page lists the first buyers with the longest records.",
        spot_fb_link="Wallets →", spot_fb_check="Token check →",
        # 9.12. (verifier): the Wallets page is a short list, the condition counts any first buyer with such a record
        spot_fb_n="That page lists only {n} {w}, so a first buyer missing from it can still have such a record.",
        spot_fb_0="The Wallets page lists no wallets yet.",
        w_dex="DexScreener", dex_paid="Paid DexScreener profile ordered {d}.", dex_nopaid="No paid DexScreener profile "
                                                                                          "seen.",
        dex_orders="Paid DexScreener orders (dated):", dex_before=" (before the entry)", dex_after=" (after the entry)",
        dex_kind={"tokenProfile": "token profile", "communityTakeover": "community takeover", "tokenAd": "ad",
                  "trendingBarAd": "trending-bar ad", "boost": "boost"},
        dex_boosts="Boosts: {n}.", dex_today="Links as seen today ({d}), not at the entry:", dex_site="website",
        w_creator="Creator wallet", cr_line="Launched {l} tokens{p}: {d} died, {c} crashed fast.",
        cr_known="Earlier graduated tokens of this creator known at the entry: {l}; {d} of them had died, {c} had "
                 "crashed fast.",
        cr_period="All graduations of this creator in our data: {n}, from {a} to {b}.",
        w_hold="Holders", w_look="Similar tokens that died", c_why_sim="Why similar", c_out="What happened",
        w_back="All winners", not_found="This winner is not in the analysis.",
        # wallets
        wal_title="Wallets: first buyers of graduated tokens", wal_h1="Wallets",
        wal_desc="Wallets that were among the first buyers of graduated tokens: public addresses with explorer links, "
                 "how often and with what result. Facts only.",
        wal_lead="Public addresses with a link to the Solscan explorer. Facts from our data only: in how many graduated "
                 "tokens the wallet was among the first buyers, how many of those reached 2× and how many died. No "
                 "wallet is labelled, and a past record says nothing certain about the next token.",
        c_first="First buyer in", c_recent="Recent tokens",
        # 10.12. (Helius plan): what the list is built from (all graduations whose first buyers we have read)
        wal_basis="Built from the first {k} buyers of each of {n} graduations from {a} to {b} ({w} {ww} in all). "
                  "Only wallets with a long or unusual record are listed.",
        # 14.12. (second round): how to read a row of a wallet in thousands of graduations (one is in 9,294 of 13,649);
        # checked on the page's own rows: their share that died is near that of all graduations of the same months
        wal_read="A wallet among the first buyers of a large share of all graduations buys much of what graduates, so "
                 "its record says more about the average graduation of the same period than about choosing well.",
        # coingecko
        cg_title="CoinGecko API: how MemeSonar uses it", cg_h1="CoinGecko API at MemeSonar",
        cg_desc="How the Graduation Survival Tracker uses CoinGecko's on-chain API, and the other MemeSonar pages built on "
                "CoinGecko and GeckoTerminal data.",
        cg_lead="The tracker's numbers come from CoinGecko's on-chain API (GeckoTerminal). Below: what each job asks for, "
                "how many calls it made, and the other MemeSonar pages built on CoinGecko data.",
        cg_pages_h="Other MemeSonar pages built on CoinGecko data",
        cg_link="Open",
        nf_title="Not found", nf_p="This page is not part of the hackathon pages.",
        json_none="not computed yet",
    ),
    "hr": dict(
        measuring="Mjeri se, vraćamo se uskoro.",
        nfa="Nije financijski savjet (Not financial advice). Ovo su prošla mjerenja, ne obećanje za sljedeći token.",
        nfa_short="Nije financijski savjet (Not financial advice).",
        en_note="Analiza piše svoje rečenice na engleskom, kao i prijava na hackathon; ovdje su prevedene, a rečenica "
                "za koju prijevod još ne postoji ostaje na engleskom.",
        what_title="Što sada: što kažu prošla bondanja", what_h1="Što sada",
        what_desc="Pravila izmjerena na prošlim bondanjima pump.fun, letsbonk i bags tokena: ulaz, uvjeti, koliko je "
                  "često uspjelo, s n, intervalom i provjerom na najnovijim podacima.",
        what_lead="Svaki okvir sažima pravila koja su vrijedila i na najnovijim podacima. Svaka brojka je prošlo mjerenje "
                  "sa svojim n, nikad signal za trgovanje.",
        what_more="Što sada →",
        finding_h="Izmjerena pravila ulaza (prošli podaci)",
        finding_none="Nijedno pravilo još nije vrijedilo na najnovijim podacima; izmjerena pravila su na stranici "
                     "„Što sada”.",
        kind={"enter": "Ulaz", "avoid": "Izbjegavaj", "wait": "Čekaj", "before_bonding": "Prije bondanja"},
        rule_ref="Pravilo iza okvira ({n}) ↓",
        rules_h="Pravila iza okvira",
        rules_p="Svako izmjereno pravilo, prvo ona koja su vrijedila i na najnovijim podacima. Interval: 95 % (Wilson). "
                "Osnovna stopa: isti ulaz bez uvjeta.",
        c_entry="Ulaz", c_factors="Uvjeti (poznati prije ulaza)", c_outcome="Ishod", c_n="n",
        c_rate="Koliko često", c_base="Osnovna stopa", c_split="Stariji mjeseci → najnoviji", c_held="Vrijedi",
        c_top="Ulaz → vrh (medijan · p75)", c_after="Cijena 24 h · 7 d nakon ulaza (medijan)",
        yes="da", no="ne",
        tried="Izmjerenih kombinacija pravila: {n}. Okvire gore pune samo pravila koja su vrijedila i na najnovijim "
              "podacima; uz toliko pokušaja neka pravila izgledaju dobro slučajno, zato se svako provjerava na kasnijim "
              "mjesecima.",
        window="Bondanja od {a} do {b} (n = {n}; launchpadi: {lp}).",
        computed="Izračunato {t} UTC.",
        method_h="Metoda jednostavnim riječima",
        inv_h="Podaci povezani za ovu analizu", inv_src="Izvor", inv_what="Što", inv_rows="Redaka", inv_period="Razdoblje",
        social_h="Spominjanja prije ulaza (samo besplatni podaci)", social_tok="Token",
        social_n="Spominjanja prije ulaza",
        social_rows="Pobjednici sa stranice Pobjednici i njihova spominjanja prije ulaza:",
        bb_h="Prije bondanja",
        bb_line="Izmjereno na {n} pump.fun lansiranja, svako ocijenjeno pri lansiranju (većina nikad ne bonda; osnovna "
                "stopa {b}): AUC {auc}, udio bondanih među najboljih 1 % {p1}, među najboljih 5 % {p5}.",
        bb_sig="Što model uzima u obzir:",
        bb_sig_none="Što model uzima u obzir (nisu nalazi: na zadnjem testu nije dao pouzdan signal):",
        bb_dir={"more": "računa se u prilog bondanju", "less": "računa se protiv bondanja"},
        bb_h_none="Prije bondanja: još nema pouzdanog signala",
        bb_none="Na zadnjem testu{span} model nije bio bolji od nasumičnog odabira.",
        bb_none_top="Na zadnjem testu{span} lansiranja koja je model ocijenio najbolje (njegovih najboljih 1 %) nisu "
                    "bondala jasno češće od svih lansiranja.",
        bb_span=" (pump.fun lansiranja od {a} do {b})",
        tested_h="Ostali uvjeti koje smo mjerili",
        tested_p="Izmjerili smo i ove uvjete. Nisu jasno promijenili ishod ili je bilo premalo tokena da bi se moglo "
                 "reći.",
        tested_p2="Gdje zaključak kaže više ili niže, sam je uvjet na starijim mjesecima ipak napravio izmjerljivu "
                  "razliku; uz to piše je li to vrijedilo i na najnovijim danima.",
        c_cond="Uvjet", c_with="S uvjetom (stariji mjeseci)", c_all="Svi takvi tokeni", c_verdict="Zaključak",
        v_none="Nema jasne razlike", v_dir={"higher": "Više", "lower": "Niže"},
        v_small={"higher": "Nešto više, ali razlika je manja od {lift}x, koliko je potrebno za nalaz",
                 "lower": "Nešto niže, ali razlika je manja od {lift}x, koliko je potrebno za nalaz"},
        v_held="vrijedilo je i na najnovijih {nd} dana", v_notheld="nije potvrđeno na najnovijih {nd} dana",
        v_few="Premalo tokena s ovim uvjetom za mjerenje (najveći n = {n}).",
        v_few_wo="Premalo tokena bez ovog uvjeta za usporedbu (n bez uvjeta = {n}).",
        src={"first buyers": "Prvi kupci poznati su samo za bondanja od {a} do {b}",
             "holder counts": "Broj holdera poznat je samo za bondanja od {a} do {b}",
             "sniper summaries": "Podaci o snajperima poznati su samo za bondanja od {a} do {b}",
             "CoinGecko trending": "CoinGeckova lista trendova čitana je samo od {a} do {b}"},
        src_n={"first buyers": "Prvi kupci poznati su samo za {n} bondanja od {a} do {b}",
               "holder counts": "Broj holdera poznat je samo za {n} bondanja od {a} do {b}",
               "sniper summaries": "Podaci o snajperima poznati su samo za {n} bondanja od {a} do {b}"},
        src_paused="; skupljanje je pauzirano od {d}",
        src_dex="Plaćene narudžbe prošlih tokena još se čitaju (dosad {n} tokena).",
        tested_line="Bez jasne razlike: {names}. {link}", tested_link="Pogledaj što smo izmjerili →",
        tested_and=" i ", tested_more="još {k} {w}",
        coll_h="Još se skuplja",
        coll_since="od {d}",
        win_title="Pobjednici: bondani tokeni koji su otišli daleko", win_h1="Pobjednici",
        win_desc="Bondani pump.fun, letsbonk i bags tokeni koji su nakon ulaza otišli daleko: zašto, kako prepoznati "
                 "sljedeće, cijena 24 h i 7 d nakon ulaza.",
        win_lead="Svaka kartica: od preporuke alata (ili ulaza po pravilu) do vrha, uvijek uz cijenu 24 h i 7 dana nakon "
                 "tog ulaza, da nijedan primjer ne izgleda kao siguran dobitak.",
        win_all="Svi pobjednici →", win_teaser_h="Pobjednici: tokeni koji su nakon ulaza otišli daleko",
        e_tool="preporuka alata", e_rule="ulaz po pravilu", e_tool_at="preporuka alata, zabilježena {t}",
        entry_at="cijena uzeta {t}", rule_link="pravilo →", lp_all="svi launchpadi",
        launched="bondao {d}", to_top="od {e} do vrha", h24="24 h nakon ulaza", d7="7 d nakon ulaza",
        top_gen={"tool": "preporuke alata", "rule": "ulaza po pravilu"},   # genitive after "od"
        now_x="danas", open="Otvori →",
        x_of="{x} cijene pri ulazu",
        w_title="{s}: zašto je otišao daleko i kako prepoznati sljedeći",
        w_desc="Token {s} nakon bondanja: ulaz, vrh, cijena 24 h i 7 d nakon ulaza, vremenska crta, prvi kupci i što su "
               "napravili slični tokeni.",
        w_facts="Činjenice", f_lp="Launchpad", f_grad="Bondao", f_fdv="Tržišna vrijednost pri bondanju", f_entry="Ulaz",
        f_top="Vrh nakon ulaza", f_after="Cijena nakon ulaza", f_token="Token",
        w_why="Zašto je otišao daleko: što se znalo pri ulazu", w_spot="Kako prepoznati sljedeći",
        w_tl="Vremenska crta",
        w_fb="Prvi kupci i njihova ranija povijest",
        w_fb_note="Ranija povijest: tokeni u našim podacima koje je taj novčanik kupio među prvima, koliko ih je doseglo "
                  "2× i koliko ih je umrlo. Samo činjenice iz naših podataka; nijedan novčanik nije označen.",
        c_wallet="Novčanik", c_time="Vrijeme (UTC)", c_prior="Raniji tokeni", c_x2="Doseglo 2×", c_dead="Umrlo",
        c_tracked="Prati ga MemeSonar", c_side="Strana", c_sol="SOL",
        w_tw="Novčanici koje MemeSonar prati: njihovi tradeovi u ovom tokenu", buy="kupnja", sell="prodaja",
        w_calls="Pozivi influencera", c_handle="Račun", c_mcap="Tržišna vrijednost pri pozivu",
        w_ment="Spominjanja kroz vrijeme", c_ment="Spominjanja",
        ment_win="Spominjanja po satu od {a} do {b} UTC. Razdoblje počinje najranijim spominjanjem prije ulaza ili "
                 "danom prije bondanja ako je to ranije, pa je u njemu svako spominjanje koje razlog broji. Prije "
                 "ulaza ({e} UTC): {n}.",
        spot_fb="Uvjet o prvom kupcu (prvi kupac čiji su raniji tokeni barem u pola slučajeva dosegli 2x) može se "
                "provjeriti na bondanom tokenu provjerom tokena: ona navodi prvih 10 kupaca tokena nakon bondanja, "
                "kad smo ih pročitali, i uz svakog koliko je ranijih tokena kupio među prvima i koliko ih je doseglo "
                "2x. Stranica Novčanici navodi prve kupce s najduljom poviješću.",
        spot_fb_link="Novčanici →", spot_fb_check="Provjera tokena →",
        spot_fb_n="Ta stranica navodi samo {n} {w}, pa prvi kupac kojeg ondje nema i dalje može imati takvu povijest.",
        spot_fb_0="Stranica Novčanici još ne navodi nijedan novčanik.",
        w_dex="DexScreener", dex_paid="Plaćeni DexScreener profil naručen {d}.",
        dex_nopaid="Plaćeni DexScreener profil nije viđen.",
        dex_orders="Plaćene DexScreener narudžbe (s datumom):", dex_before=" (prije ulaza)", dex_after=" (nakon ulaza)",
        dex_kind={"tokenProfile": "profil tokena", "communityTakeover": "preuzimanje zajednice", "tokenAd": "oglas",
                  "trendingBarAd": "oglas u traci trendova", "boost": "boost"},
        dex_boosts="Boostovi: {n}.", dex_today="Poveznice kako izgledaju danas ({d}), ne pri ulazu:",
        dex_site="web stranica",
        w_creator="Novčanik kreatora", cr_line="Lansirao {l} tokena{p}: {d} umrlo, {c} se naglo srušilo.",
        cr_known="Raniji bondani tokeni ovog kreatora poznati pri ulazu: {l}; {d} ih je umrlo, {c} se naglo srušilo.",
        cr_period="Sva bondanja ovog kreatora u našim podacima: {n}, od {a} do {b}",   # the date ends with "."
        w_hold="Holderi", w_look="Slični tokeni koji su umrli", c_why_sim="Zašto sličan", c_out="Što se dogodilo",
        w_back="Svi pobjednici", not_found="Ovog pobjednika nema u analizi.",
        wal_title="Novčanici: prvi kupci bondanih tokena", wal_h1="Novčanici",
        wal_desc="Novčanici koji su bili među prvim kupcima bondanih tokena: javne adrese s poveznicom na explorer, "
                 "koliko često i s kojim ishodom. Samo činjenice.",
        wal_lead="Javne adrese s poveznicom na Solscan explorer. Samo činjenice iz naših podataka: u koliko je bondanih "
                 "tokena novčanik bio među prvim kupcima, koliko ih je doseglo 2× i koliko ih je umrlo. Nijedan "
                 "novčanik nije označen, a prošla povijest ne govori ništa sigurno o sljedećem tokenu.",
        c_first="Prvi kupac u", c_recent="Nedavni tokeni",
        wal_basis="Izrađeno od prvih {k} kupaca svakog od {n} bondanja od {a} do {b} (ukupno {w} {ww}). Navedeni su "
                  "samo novčanici s dugom ili neuobičajenom poviješću.",
        wal_read="Novčanik koji je među prvim kupcima velikog dijela svih bondanja kupuje mnogo od onoga što bonda, pa "
                 "njegov rezultat više govori o prosječnom bondanju istog razdoblja nego o dobrom odabiru.",
        cg_title="CoinGecko API: kako ga MemeSonar koristi", cg_h1="CoinGecko API u MemeSonaru",
        cg_desc="Kako Graduation Survival Tracker koristi CoinGeckov on-chain API i ostale MemeSonar stranice napravljene "
                "na podacima CoinGecka i GeckoTerminala.",
        cg_lead="Brojke trackera dolaze iz CoinGeckova on-chain API-ja (GeckoTerminal). Ispod: što koji posao traži, "
                "koliko je poziva napravio i ostale MemeSonar stranice napravljene na CoinGecko podacima.",
        cg_pages_h="Ostale MemeSonar stranice na CoinGecko podacima",
        cg_link="Otvori",
        nf_title="Nije pronađeno", nf_p="Ova stranica nije dio hackathon stranica.",
        json_none="not computed yet",
    ),
}

# 9.12. (judges): the conditions in a few words, for the overview's line on what made no clear difference (lane
# HK-ANALIZA's factor keys; an unknown key is left out of the line)
SHORT = {
    "en": {"calls1": "influencer calls", "calls2": "calls from 2 or more influencers",
           "good_caller": "calls by influencers with a good record", "tracked_buy": "buys by tracked wallets",
           "mentions": "X mentions", "dex_paid": "paid DexScreener orders",
           "fb_good": "first buyers with a good record", "fb_dead": "first buyers whose tokens mostly died",
           "creator_prior": "a creator's earlier graduation", "creator_dead": "a creator's earlier token that died",
           "steady_vol": "steady volume", "holder_growth": "fast holder growth", "sniper_conc": "sniper concentration",
           "early_dump": "early selling", "trending": "CoinGecko trending", "liq_deep": "deep liquidity"},
    "hr": {"calls1": "pozivi influencera", "calls2": "pozivi 2 ili više influencera",
           "good_caller": "pozivi influencera s dobrom poviješću", "tracked_buy": "kupnje praćenih novčanika",
           "mentions": "spominjanja na X-u", "dex_paid": "plaćene DexScreener narudžbe",
           "fb_good": "prvi kupci s dobrom poviješću", "fb_dead": "prvi kupci čiji su tokeni većinom umrli",
           "creator_prior": "raniji bondani token kreatora", "creator_dead": "raniji umrli token kreatora",
           "steady_vol": "stalan promet", "holder_growth": "brz rast broja holdera",
           "sniper_conc": "koncentracija snajpera", "early_dump": "rana prodaja", "trending": "CoinGecko trendovi",
           "liq_deep": "duboka likvidnost"},
}
SHORT_MAX = 4
# 14.12. (judge check): the "Wait" box's title in a cache computed before that day ("waiting" read as advice)
TITLE_NOW = {"In the past: waiting": "In the past: how later entries fared"}
NUMBER_BOXES = ("enter", "avoid", "wait")   # the boxes whose lines are measured percentages
BOND_AUC_MIN = 0.55   # lane HK-ANALIZA's threshold, for an older cache without "reliable"
LIFT_MIN = 1.2        # lane HK-ANALIZA's LIFT: a finding is at least 1.2x the base rate (or at most 1/1.2 of it)

# The other MemeSonar pages built on CoinGecko / GeckoTerminal data: (EN path, HR path, title, what it shows, the data)
CG_PAGES = {
    "en": [
        ("/graduation-survival", "Graduation Survival Tracker",
         "How many graduated pump.fun, letsbonk and bags tokens are alive after 1 hour, 1 day and 7 days (30, 60 and "
         "90 days are still being collected), how they die and who launches them again.",
         "CoinGecko on-chain API (GeckoTerminal): new pools, hourly, minute and daily OHLCV, trades, token info."),
        ("/graduation-survival/check", "Token check",
         "Paste a token address: did it graduate, is it still alive, who launched it, was it a rug in its first 6 hours.",
         "CoinGecko on-chain API: the token's pools and hourly OHLCV, at most two calls per check."),
        ("/graduation-survival/api-usage", "The judges' API card",
         "Every CoinGecko call the tracker made, per day and per job.",
         "The tracker's own count of its CoinGecko requests."),
        ("/solana-meme-coins", "Solana meme coin pages",
         "The top Solana meme coins, each with its own page (/coin/<name>): price history, holders, exchanges.",
         "GeckoTerminal daily candles and token info (holders); CoinGecko: on which exchanges a coin is listed."),
        ("/macro-situation", "Macro situation",
         "What moves the whole market today: Bitcoin dominance, total market value and the spot volume of the big "
         "exchanges, next to funding and liquidations.",
         "CoinGecko /global (Bitcoin dominance, total market value) and exchange volume charts."),
    ],
    "hr": [
        ("/hr/prezivljavanje-nakon-bondanja", "Graduation Survival Tracker",
         "Koliko je bondanih pump.fun, letsbonk i bags tokena živo nakon 1 sata, 1 dana i 7 dana (30, 60 i 90 dana "
         "još se skuplja), kako umiru i tko ih ponovno lansira.",
         "CoinGeckov on-chain API (GeckoTerminal): novi poolovi, satne, minutne i dnevne OHLCV svijeće, tradeovi, "
         "podaci o tokenu."),
        ("/hr/provjera-bondanja", "Provjera tokena",
         "Zalijepi adresu tokena: je li bondao, je li još živ, tko ga je lansirao, je li doživio rug u prvih 6 sati.",
         "CoinGeckov on-chain API: poolovi tokena i satne OHLCV svijeće, najviše dva poziva po provjeri."),
        ("/graduation-survival/api-usage", "API kartica za suce",
         "Svaki CoinGecko poziv trackera, po danu i po poslu (na engleskom).",
         "Trackerovo vlastito brojanje CoinGecko zahtjeva."),
        ("/hr/solana-meme-coini", "Stranice Solana meme coina",
         "Najveći Solana meme coini, svaki sa svojom stranicom (/hr/coin/<ime>): povijest cijene, holderi, burze.",
         "GeckoTerminal dnevne svijeće i podaci o tokenu (holderi); CoinGecko: na kojim je burzama coin izlistan."),
        ("/hr/makro-situacija", "Makro situacija",
         "Što danas pokreće cijelo tržište: dominacija Bitcoina, ukupna tržišna vrijednost i spot volumen velikih burzi, "
         "uz funding i likvidacije.",
         "CoinGecko /global (dominacija Bitcoina, ukupna tržišna vrijednost) i grafovi volumena burzi."),
    ],
}

CSS = """<style>
.hkp-lead{font-size:16px;max-width:820px;margin:6px 0 12px}
.hkp-nfa{display:inline-block;font-weight:650;font-size:14px;margin:6px 0 10px;padding:6px 10px;border-radius:10px;
background:var(--soft);border:1px solid var(--line)}
.hk-boxes{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr));gap:12px;margin:10px 0 8px}
.hk-box{background:#fff3bf;color:#2b2100;border:1px solid #d9b300;border-radius:16px;padding:14px 16px;min-width:0;
overflow-wrap:anywhere}
.hk-box h3{margin:0 0 6px;font-size:16.5px;line-height:1.3;color:#2b2100}
.hk-box p{margin:5px 0 0;font-size:14.5px;line-height:1.45;color:#2b2100}
.hk-box .k{display:inline-block;font-size:11.5px;font-weight:750;letter-spacing:.05em;text-transform:uppercase;
color:#5c4400;margin-bottom:4px}
.hk-box a{color:#4a3500;font-weight:650;text-decoration:underline}
.hkp-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:12px;margin:10px 0}
.hkp-card{border:1px solid var(--line);border-radius:16px;padding:14px 16px;background:#fff;min-width:0;
overflow-wrap:anywhere}
.hkp-card h3{margin:0 0 4px;font-size:17px}.hkp-card p{margin:4px 0;font-size:14px;line-height:1.45}
.hkp-card .hkp-m{color:var(--mut);font-size:13px}.hkp-card .hkp-x{font-size:20px;font-weight:800;margin:6px 0 2px;
font-variant-numeric:tabular-nums}.hkp-card a.hkp-o{font-weight:650}
.hkp-dl{display:grid;grid-template-columns:minmax(0,200px) minmax(0,1fr);gap:6px 14px;margin:8px 0;font-size:14.5px}
.hkp-dl dt{color:var(--mut)}.hkp-dl dd{margin:0;overflow-wrap:anywhere}
.hkp-tl{margin:6px 0;padding-left:20px}.hkp-tl li{margin:5px 0;font-size:14.5px}.hkp-tl time{color:var(--mut);
font-variant-numeric:tabular-nums;margin-right:6px}
.hkp-w code{font-size:12.5px;word-break:break-all}.hk-tw .hkp-w code{display:inline-block;max-width:16em}
.hk-tw td code{word-break:break-all}
@media(max-width:600px){.hkp-dl{grid-template-columns:1fr}.hkp-dl dt{margin-top:6px}}
</style>"""


# ---------- the cache -------------------------------------------------------------------------------------------------

def cache_path():
    """Where lane HK-ANALIZA writes the cache (longtail/store.path's folder, without creating anything)."""
    base = os.environ.get("LONGTAIL_DIR") or os.path.join(os.environ.get("DATA_DIR", "."), "longtail_data")
    return os.path.join(base, CACHE_NAME)


def _read_direct(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("v") == VERSION else None


def _read():
    try:   # import_module consults sys.modules first (a plain "from longtail import" would take the package attribute)
        hkanaliza = importlib.import_module("longtail.hkanaliza")
    except ImportError:   # before lane HK-ANALIZA is merged: the same file, read directly
        return _read_direct(cache_path())
    fn = getattr(hkanaliza, "read_cache", None)
    if not callable(fn):
        return _read_direct(cache_path())
    d = fn()
    return d if isinstance(d, dict) and d.get("v") == VERSION else None


def load():
    """The analysis dict (contract v = 1) or None; read again only when the file changed. Never raises."""
    path = cache_path()
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        key = (path, None, None)
    with _memo_lock:
        if _memo["key"] == key:
            return _memo["d"]
    try:
        d = _read() if key[1] is not None else None
    except Exception as e:  # noqa: BLE001 - a broken cache is "being measured", never a 500
        print(f"hkpages: cache: {type(e).__name__}: {e}"[:200], flush=True)
        d = None
    with _memo_lock:
        _memo.update(key=key, d=d, json=None)
    return d


def _clean(x, depth=0):
    """The cache with every NaN or infinity as null (strict JSON), at most 12 levels deep."""
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if depth > 12:
        return None
    if isinstance(x, dict):
        return {str(k): _clean(v, depth + 1) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v, depth + 1) for v in x]
    return x


def analysis_json():
    """(code, body bytes) for /hackathon/analysis.json: the cache as JSON, or 404 with a short JSON error."""
    d = load()
    if not d:
        return 404, json.dumps({"error": T["en"]["json_none"]}).encode("utf-8")
    with _memo_lock:
        if _memo["d"] is d and _memo["json"] is not None:
            return 200, _memo["json"]
    body = json.dumps(_clean(d), ensure_ascii=False, allow_nan=False, default=str).encode("utf-8")
    with _memo_lock:
        if _memo["d"] is d:
            _memo["json"] = body
    return 200, body


# ---------- safe readers and formatting -------------------------------------------------------------------------------

def _d(x):
    return x if isinstance(x, dict) else {}


def _l(x):
    return x[:MAX_ROWS] if isinstance(x, list) else []


def _isnum(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _s(x, cap=MAX_TEXT):
    """A text from the cache: str (numbers as text), never "None"/"nan"; cut at `cap`."""
    if isinstance(x, str):
        s = x.strip()
    elif _isnum(x):
        s = str(x)
    else:
        return ""
    if s.lower() in ("none", "nan", "null", "inf", "-inf"):
        return ""
    return s[:cap]


def _dec(v, d, lang):
    s = f"{v:,.{d}f}"
    return s if lang == "en" else s.replace(",", " ").replace(".", ",").replace(" ", ".")


def _num(x, lang):
    return _dec(x, 0, lang) if _isnum(x) else "–"


def _pct(x, lang):
    if not _isnum(x):
        return "–"
    v = x * 100
    s = _dec(v, 1 if 0 < abs(v) < 10 else 0, lang)
    return s + "%" if lang == "en" else s + " %"


def _x(x, lang):
    """A multiple of the entry price: 3.2×, 0.45×; "–" without a number."""
    if not _isnum(x) or x < 0:
        return "–"
    if x == 0:
        return "0×"
    if x < 0.001:
        return "< " + _dec(0.001, 3, lang) + "×"
    d = 3 if x < 0.01 else (2 if x < 1 else (1 if x < 100 else 0))   # a dead token's 0.004× never reads as 0.00×
    return _dec(x, d, lang) + "×"


def _usd(x, lang):
    if not _isnum(x) or x < 0:
        return "–"
    for div, u in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if x >= div:
            return "$" + _dec(x / div, 1 if x / div < 100 else 0, lang) + u
    return "$" + _dec(x, 0, lang)


def _gm(ts):
    """time.gmtime of a plausible timestamp, else None (9.12., second review: an absurd one cost a whole block)."""
    if not _isnum(ts) or ts <= 0:
        return None
    try:
        return time.gmtime(ts)
    except (OverflowError, OSError, ValueError):
        return None


def _date(ts, lang):
    t = _gm(ts)
    if t is None:
        return "–"
    return time.strftime("%d %b %Y", t).lstrip("0") if lang == "en" else f"{t.tm_mday}. {t.tm_mon}. {t.tm_year}."


def _stamp(ts):
    t = _gm(ts)
    return "–" if t is None else time.strftime("%Y-%m-%d %H:%M", t)


def _band(r, lang):
    """rate (lo–hi) of a dict with rate/lo/hi, or "–"."""
    r = _d(r)
    if not _isnum(r.get("rate")):
        return "–"
    out = _pct(r["rate"], lang)
    if _isnum(r.get("lo")) and _isnum(r.get("hi")):
        out += f" ({_pct(r['lo'], lang).replace(' %', '').replace('%', '')}–{_pct(r['hi'], lang)})"
    return out


def _is_addr(a):
    return isinstance(a, str) and bool(B58.fullmatch(a))


def wallet_link(a):
    """A wallet address with its Solscan link (the address in full), or "" for anything that is not one."""
    if not _is_addr(a):
        return ""
    return (f'<a class=hkp-w href="{SOLSCAN}{a}" rel="nofollow noopener" target=_blank><code>{a}</code></a>')


def _check_path(lang):
    try:
        from ui import ltcheck
        return ltcheck.PATHS[lang]
    except Exception:  # noqa: BLE001
        return None


def _token_link(lang, symbol, pool):
    """The symbol, linked to the token check of its pool (our own page) when the pool is an address."""
    s = esc(_s(symbol, 40) or "?")
    ck = _check_path(lang)
    if ck and _is_addr(pool):
        return f'<a href="{esc(ck)}?pool={pool}" rel=nofollow>{s}</a>'
    return s


def _tw(head, rows):
    if not rows:
        return ""
    return ("<div class=hk-tw><table><tr>" + "".join(f"<th{' class=n' if n else ''}>{esc(h)}</th>" for h, n in head)
            + "</tr>" + "".join(rows) + "</table></div>")


def _en_note(lang, d):
    """9.12. (second review): on a Croatian page, one line that the analysis' own sentences are English (lane
    HK-ANALIZA writes them in English only); "" in English or without the cache."""
    return f"<p class=hk-note>{esc(T['hr']['en_note'])}</p>" if lang == "hr" and d else ""


def _measuring(lang):
    return f"<p class=hk-msg>{esc(T[lang]['measuring'])}</p>"


def _nfa(lang, short=False):
    return f"<p class=hkp-nfa>{esc(T[lang]['nfa_short' if short else 'nfa'])}</p>"


def _credit(lang):
    """14.12. (HK-PRIJAVA; the track's rule "Credit the data"): the source credit under a block of numbers that come
    from CoinGecko data, the tracker's own line (ui/longtailpub.credit: "Data by CoinGecko API" as a link, the brand
    phrase in English on the Croatian pages too). Only under a block that shows data, never under "being measured".
    "" when the tracker's module cannot be loaded (the block stands without the line)."""
    try:
        from ui import longtailpub
        return longtailpub.credit(lang)
    except Exception as e:  # noqa: BLE001
        print(f"hkpages: credit: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def _no_addr(s):
    """A text for the overview page, which never shows an address: "" when it holds one."""
    return "" if B58_IN.search(s) else s


def path_of(key, lang):
    if key == "overview":
        return OVERVIEW[0 if lang == "en" else 1]
    return SUB[key][0 if lang == "en" else 1]


def winner_path(slug, lang):
    return WIN_PREFIX["en" if lang == "en" else "hr"] + slug


# ---------- Croatian for lane HK-ANALIZA's sentences -------------------------------------------------------------------
# 9.12. (integration, judge read): lane HK-ANALIZA writes its sentences in English only, so the Croatian pages showed
# English boxes, table cells half in each language ("still trading 6 h after bonding (svi launchpadi)") and English
# reasons. Each sentence lane A builds from a known template is rendered in Croatian here, its numbers taken from the
# sentence itself (or, for a rule's sentence, from the rule's own fields); a sentence that matches no template stays as
# it came (English), so a changed template in lane A never shows a wrong translation.

def _hn(s):
    """A number written by lane A ("5,706", "0.30", "1.5M $") in the Croatian way ("5.706", "0,30", "1,5M $")."""
    return (s or "").replace(",", "\x00").replace(".", ",").replace("\x00", ".")


# the entry as a phrase after "tokeni" that reads in both tenses (the table's definition, the past sentence)
HR_ENTRY = ((re.compile(r"still trading (\d+) h after bonding"), "još u trgovanju {0} h nakon bondanja"),
            (re.compile(r"that first reached (\S+ ?\$) market cap"), "pri prvom dosezanju tržišne vrijednosti od {0}"),
            (re.compile(r"at a recommendation the tool recorded at the time"),
             "pri preporuci koju je alat tada zabilježio"))
HR_FACTOR = {
    "at least one influencer call before the entry": "barem jedan poziv influencera prije ulaza",
    "calls from 2 or more influencers before the entry": "pozivi 2 ili više influencera prije ulaza",
    "a call before the entry by an influencer whose earlier calls (5+) doubled within 24 h at least 40 % of the time":
        "poziv prije ulaza od influencera čiji su se raniji pozivi (5+) udvostručili unutar 24 h barem u 40 % slučajeva",
    "a buy by a wallet we already tracked, before the entry": "kupnja novčanika koji smo već pratili, prije ulaza",
    "a first buyer whose earlier tokens went 2x at least half the time (3+ finished tokens)":
        "prvi kupac čiji su raniji tokeni barem u pola slučajeva dosegli 2x (3+ završena tokena)",
    "3 or more first buyers whose earlier tokens mostly died": "3 ili više prvih kupaca čiji su raniji tokeni većinom umrli",
    "a creator who had launched an earlier graduation": "kreator koji je već lansirao raniji bondani token",
    "a creator whose earlier graduation had already died": "kreator čiji je raniji bondani token već umro",
    "a mention in the free X feed before the entry": "spominjanje u besplatnom X feedu prije ulaza",
    "a paid DexScreener order (profile, ad or boost) before the entry":
        "plaćena DexScreener narudžba (profil, oglas ili boost) prije ulaza",
    "holders up by half or more in the first hour": "broj holdera porastao za pola ili više u prvom satu",
    "the 5 biggest buyers taking half or more of the buy volume of the first 30 minutes":
        "5 najvećih kupaca s pola ili više volumena kupnji u prvih 30 minuta",
    # 10.12.: the old label of an analysis cached before the fix (it said 5 minutes; the measurement is 30 minutes)
    "the top 5 first buyers taking half or more of the first 5 minutes' buys":
        "5 najvećih kupaca s pola ili više volumena kupnji u prvih 30 minuta",
    "half or more of the early buyers selling within 30 minutes": "pola ili više ranih kupaca prodalo je unutar 30 minuta",
    # 10.12.: early_dump's label as the data measures it (the buyers of the first 5 minutes)
    "half or more of the first 5 minutes' buyers selling within 30 minutes":
        "pola ili više kupaca prvih 5 minuta prodalo je unutar 30 minuta",
    "a place on CoinGecko's trending list before the entry": "mjesto na CoinGeckovoj listi trendova prije ulaza",
}
def _hr_last_hours(n):
    """9.12. (review): "zadnja 3 sata" after 2-4 (not 12-14), else "zadnjih 6 sati"."""
    n = int(n)
    return f"zadnja {n} sata" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else f"zadnjih {n} sati"


HR_FACTOR_RX = (
    (re.compile(r"at least (\S+) \$ traded in each of the last (\d+) hours"),
     lambda m: f"barem {_hn(m[1])} $ prometa u svakom od {_hr_last_hours(m[2])}"),
    (re.compile(r"liquidity of (\S+) \$ or more at graduation"),
     lambda m: f"likvidnost od {_hn(m[1])} $ ili više pri bondanju"),
)
# 9.12. (judge audit): the outcomes follow the tracker's rule (still trading), not "the price held": "i dalje se
# trguje" (an older cache's "were still alive" reads the same way)
HR_OUTCOME = {"went 2x before halving": "dosegli 2x prije pada na pola",
              "were still trading 24 h after the entry": "i dalje bili u trgovanju 24 h nakon ulaza",
              "were still trading 7 days after bonding": "i dalje bili u trgovanju 7 dana nakon bondanja",
              "were still alive 24 h after the entry": "i dalje bili u trgovanju 24 h nakon ulaza",
              "were still alive 7 days after bonding": "i dalje bili u trgovanju 7 dana nakon bondanja"}
HR_OUTCOME_CELL = {"went 2x before halving": "2x prije pada na pola",
                   "were still trading 24 h after the entry": "i dalje se trguje 24 h nakon ulaza",
                   "were still trading 7 days after bonding": "i dalje se trguje 7 dana nakon bondanja",
                   "were still alive 24 h after the entry": "i dalje se trguje 24 h nakon ulaza",
                   "were still alive 7 days after bonding": "i dalje se trguje 7 dana nakon bondanja"}
WEAK_EN, WEAK_HR = "The effect has weakened lately: ", "Učinak je u zadnje vrijeme oslabio: "
HR_TITLE = {"In the past: more often 2x": "U prošlosti: češće 2x",
            "In the past: more often still trading 7 days after bonding":
                "U prošlosti: češće i dalje u trgovanju 7 dana nakon bondanja",
            "In the past: more often still trading 24 h after the entry":
                "U prošlosti: češće i dalje u trgovanju 24 h nakon ulaza",
            "In the past: more often alive": "U prošlosti: češće i dalje u trgovanju",
            "In the past: worse than average": "U prošlosti: lošije od prosjeka",
            "In the past: waiting": "U prošlosti: kako su prošli kasniji ulazi",
            "In the past: how later entries fared": "U prošlosti: kako su prošli kasniji ulazi",
            "Before bonding": "Prije bondanja",
            "Before bonding: no reliable signal yet": "Prije bondanja: još nema pouzdanog signala",
            "Few rules held": "Vrijedilo je malo pravila", "Being measured": "Mjeri se"}
HR_PAID = {"token profile": "profil tokena", "community takeover": "preuzimanje zajednice", "ad": "oglas",
           "trending-bar ad": "oglas u traci trendova", "boost": "boost"}
HR_BOND = {"the size of the creator's own first buy": "veličina kreatorove prve kupnje",
           "the creator bought nothing": "kreator nije ništa kupio",
           "the creator bought more than 2 SOL": "kreator je kupio više od 2 SOL",
           "how many tokens the creator launched in 24 h": "koliko je tokena kreator lansirao u 24 h",
           "how many earlier tokens of the creator had a known outcome": "koliko ranijih tokena kreatora ima poznat ishod",
           "an earlier token of the creator had bonded": "raniji token kreatora je bondao",
           "an earlier token of the creator had reached 10k $": "raniji token kreatora je dosegao 10k $",
           "Mayhem Mode": "Mayhem Mode", "a seasonal name": "sezonsko ime",
           "launched outside the usual pool": "lansiran izvan uobičajenog poola",
           "how many launches there were in the last 10 minutes": "koliko je lansiranja bilo u zadnjih 10 minuta"}
# 9.12. (verifier): the data table's source column (lane A's short source names) in Croatian; "tracker" is the
# product's name on the Croatian pages too
HR_INV_SOURCE = {"kol": "influenceri", "wallets": "novčanici", "hype": "spominjanja", "tool": "alat",
                 "dexscreener": "DexScreener", "bondmodel": "model bondanja", "coingecko": "CoinGecko",
                 "solana": "Solana"}
HR_SOURCE = {"first buyers": "prvi kupci", "holder counts": "broj holdera", "CoinGecko trending": "CoinGecko trendovi"}
HR_EXACT = {
    # boxes
    "The model sees only what is known at the launch; it is checked on launches it never saw. Not financial advice.":
        "Model vidi samo ono što je poznato pri lansiranju; provjerava se na lansiranjima koja nije vidio. Nije "
        "financijski savjet.",
    "We show only what held, so this page says less rather than guessing. Not financial advice.":
        "Prikazujemo samo ono što je vrijedilo, pa ova stranica radije kaže manje nego da nagađa. Nije financijski "
        "savjet.",
    # winners
    "The creator's first graduation: none earlier was known at the entry.":
        "Prvo bondanje kreatora: pri ulazu nije bilo poznato nijedno ranije.",
    "None of the measured conditions was present at the entry: it matched only the entry rule.":
        "Pri ulazu nije bio prisutan nijedan izmjereni uvjet: odgovarao je samo pravilu ulaza.",
    "Watch the same entry and compare with the lookalikes below: a similar start often ended in a death within days. "
    "Not financial advice.":
        "Prati isti ulaz i usporedi ga sa sličnim tokenima ispod: sličan početak često je završio smrću u nekoliko dana. "
        "Nije financijski savjet.",
    # method
    "Every condition uses only what was known before the entry: calls, wallet buys, paid orders and mentions with an "
    "earlier timestamp, and a wallet's or creator's record only from tokens that had finished by then; calls count "
    "only when read live from accounts we already followed, never from a search for a token that had already moved or "
    "from an account found that way.":
        "Svaki uvjet koristi samo ono što je bilo poznato prije ulaza: pozive, kupnje novčanika, plaćene narudžbe i "
        "spominjanja s ranijim vremenom, a povijest novčanika ili kreatora samo iz tokena koji su do tada završili; "
        "pozivi se broje samo kad su pročitani uživo s računa koje smo već pratili, nikad iz pretrage za tokenom koji "
        "je već narastao ni s računa nađenog na taj način.",
    "The intervals overlap: no clear difference.": "Intervali se preklapaju: nema jasne razlike.",
    "Not financial advice.": "Nije financijski savjet.",
    "On its latest test, the model was no better than picking at random.":
        "Na zadnjem testu model nije bio bolji od nasumičnog odabira.",
    "On its latest test, the launches it scored highest (its top 1 %) did not bond clearly more often than all "
    "launches.":
        "Na zadnjem testu lansiranja koja je model ocijenio najbolje (njegovih najboljih 1 %) nisu bondala jasno "
        "češće od svih lansiranja.",
    "Free data only; not financial advice.": "Samo besplatni podaci; nije financijski savjet.",
    # collecting and inventory
    "DexScreener profile, boosts, links and paid orders 30 minutes and 2 hours after bonding":
        "DexScreener profil, boostovi, poveznice i plaćene narudžbe 30 minuta i 2 sata nakon bondanja",
    "Paid DexScreener orders of past graduations, with their payment time":
        "Plaćene DexScreener narudžbe prošlih bondanja, s vremenom plaćanja",
    "graduations with a price path (one per token)": "bondanja s putanjom cijene (jedno po tokenu)",
    "entries measured (age, market cap, tool)": "izmjereni ulazi (dob, tržišna vrijednost, alat)",
    "hourly candles (about)": "satne svijeće (približno)",
    "trades of the first 30 minutes (about)": "tradeovi prvih 30 minuta (približno)",
    "graduations with their first buyers": "bondanja s prvim kupcima",
    # 10.12. (Helius plan): the first buyers by where they were read
    "stored early trades and first buys (about)": "spremljeni rani tradeovi i prve kupnje (približno)",
    "graduations with their first buyers (the first 10 per token)": "bondanja s prvim kupcima (prvih 10 po tokenu)",
    "first buyers from every stored trade of the first 30 minutes":
        "prvi kupci iz svih spremljenih tradeova prvih 30 minuta",
    "first buyers from CoinGecko's trades read back to the graduation":
        "prvi kupci iz CoinGeckovih tradeova čitanih unatrag do bondanja",
    "first buyers from Solana's transaction history, read from the bonding moment":
        "prvi kupci iz povijesti transakcija na Solani, čitani od trenutka bondanja",
    "graduations whose first-buyer read found no buys": "bondanja u kojima čitanje prvih kupaca nije našlo kupnje",
    "influencer calls of these tokens read live from followed accounts":
        "pozivi influencera za ove tokene, čitani uživo s praćenih računa",
    "tracked wallets' trades of these tokens": "tradeovi praćenih novčanika u ovim tokenima",
    "free X mentions of these tokens": "besplatna spominjanja ovih tokena na X-u",
    "recommendations the tool recorded": "preporuke koje je alat zabilježio",
    "tokens whose paid orders were read": "tokeni čije su plaćene narudžbe pročitane",
    "pump.fun launches in the bonding model's test": "pump.fun lansiranja u testu modela bondanja",
}
_P = r"(\S+ %)"            # a percentage as lane A writes it ("72 %")
_N = r"([\d,]+)"           # a count ("5,706")


def _calls_word(n):
    n = int(n)
    return "poziv" if n % 10 == 1 and n % 100 != 11 else "poziva"


def _hr_at(m):
    return f" pri {_hn(m)}" if m else ""


def _hr_n(m):
    return f" (n = {_hn(m)})" if m else ""


HR_RX = (
    # boxes
    # 9.12. (judge audit): each median price with its n; "Not financial advice." after it is its own sentence
    (rf"Price after the entry \(median\): (\S+) after 24 h(?: \(n = {_N}\))? and (\S+) after 7 days(?: \(n = {_N}\))?; "
     rf"from the entry to the top: median (\S+)\.",
     lambda m: f"Cijena nakon ulaza (medijan): {_hn(m[1])} nakon 24 h{_hr_n(m[2])} i {_hn(m[3])} nakon 7 dana"
               f"{_hr_n(m[4])}; od ulaza do vrha: medijan {_hn(m[5])}."),
    (rf"Still trading does not mean the price held: 7 days after the entry the median price was (\S+) the entry "
     rf"price(?: \(n = {_N}\))?, 24 h after it (\S+)(?: \(n = {_N}\))?; from the entry to the top: median (\S+)\.",
     lambda m: f"To što se i dalje trguje ne znači da je cijena izdržala: 7 dana nakon ulaza medijan cijene bio je "
               f"{_hn(m[1])} cijene pri ulazu{_hr_n(m[2])}, 24 h nakon ulaza {_hn(m[3])}{_hr_n(m[4])}; od ulaza do "
               f"vrha: medijan {_hn(m[5])}."),
    (rf"Over the whole period: {_P} \(95 % interval {_P}-{_P}, n = {_N}\) against {_P} for all such tokens "
     rf"\(n = {_N}\); on the older months, where the rule was found: {_P} \(95 % interval {_P}-{_P}, n = {_N}\)\.",
     lambda m: f"Za cijelo razdoblje: {m[1]} (95 % interval {m[2]}–{m[3]}, n = {_hn(m[4])}) naspram {m[5]} za sve "
               f"takve tokene (n = {_hn(m[6])}); na starijim mjesecima, na kojima je pravilo pronađeno: {m[7]} (95 % "
               f"interval {m[8]}–{m[9]}, n = {_hn(m[10])})."),
    (rf"Too few such tokens on the newest (\d+) days to check \(n = {_N}\)\.",
     lambda m: f"Na najnovijih {m[1]} dana premalo je takvih tokena za provjeru (n = {_hn(m[2])})."),
    (rf"On the newest (\d+) days, of tokens still trading (\d+) h after bonding, {_P} were still trading 7 days after "
     rf"bonding \(95 % interval {_P}-{_P}, n = {_N}\); of those still trading (\d+) h after bonding, {_P} \(95 % "
     rf"interval {_P}-{_P}, n = {_N}\)\.",
     lambda m: f"Na najnovijih {m[1]} dana, od tokena koji su se još trgovali {m[2]} h nakon bondanja, {m[3]} ih je i "
               f"dalje bilo u trgovanju 7 dana nakon bondanja (95 % interval {m[4]}–{m[5]}, n = {_hn(m[6])}); od onih "
               f"koji su se još trgovali {m[7]} h nakon bondanja, {m[8]} (95 % interval {m[9]}–{m[10]}, "
               f"n = {_hn(m[11])})."),
    (rf"Over the whole period: {_P} \(95 % interval {_P}-{_P}, n = {_N}\) and {_P} \(95 % interval {_P}-{_P}, "
     rf"n = {_N}\); on the older months: {_P} \(95 % interval {_P}-{_P}, n = {_N}\) and {_P} \(95 % interval "
     rf"{_P}-{_P}, n = {_N}\)\.",
     lambda m: f"Za cijelo razdoblje: {m[1]} (95 % interval {m[2]}–{m[3]}, n = {_hn(m[4])}) i {m[5]} (95 % interval "
               f"{m[6]}–{m[7]}, n = {_hn(m[8])}); na starijim mjesecima: {m[9]} (95 % interval {m[10]}–{m[11]}, "
               f"n = {_hn(m[12])}) i {m[13]} (95 % interval {m[14]}–{m[15]}, n = {_hn(m[16])})."),
    (rf"Checked on the newest (\d+) days: {_P} \(95 % interval {_P}-{_P}, n = {_N}\) against {_P}, so the interval "
     rf"stayed (above|below) the base rate there\. Not financial advice\.",
     lambda m: f"Provjereno na najnovijih {m[1]} dana: {m[2]} (95 % interval {m[3]}–{m[4]}, n = {_hn(m[5])}) naspram "
               f"{m[6]}, pa je interval ondje ostao {'iznad' if m[7] == 'above' else 'ispod'} osnovne stope. Nije "
               f"financijski savjet."),
    (rf"Checked on the newest (\d+) days: {_P} \(n = {_N}\) against {_P}\. Not financial advice\.",
     lambda m: f"Provjereno na najnovijih {m[1]} dana: {m[2]} (n = {_hn(m[3])}) naspram {m[4]}. Nije financijski "
               f"savjet."),
    (rf"In the past \(older months\), of tokens still trading (\d+) h after bonding, {_P} were (?:alive|still "
     rf"trading) 7 days after bonding \(95 % interval {_P}-{_P}, n = {_N}\); of those still trading (\d+) h after "
     rf"bonding, {_P} \(95 % interval {_P}-{_P}, n = {_N}\)\.",
     lambda m: f"U prošlosti (stariji mjeseci), od tokena koji su se još trgovali {m[1]} h nakon bondanja, {m[2]} ih je "
               f"i dalje bilo u trgovanju 7 dana nakon bondanja (95 % interval {m[3]}–{m[4]}, n = {_hn(m[5])}); od "
               f"onih koji su se još trgovali {m[6]} h nakon bondanja, {m[7]} (95 % interval {m[8]}–{m[9]}, "
               f"n = {_hn(m[10])})."),
    (rf"Of the tokens trading at both ages, the price (\d+) h after bonding was a median (\S+) of the price (\d+) h "
     rf"after bonding, and at least as high in {_P} of cases \(n = {_N}\)\.",
     lambda m: f"Kod tokena koji su se trgovali u obje dobi, cijena {m[1]} h nakon bondanja bila je u medijanu "
               f"{_hn(m[2])} cijene {m[3]} h nakon bondanja, a barem jednako visoka u {m[4]} slučajeva "
               f"(n = {_hn(m[5])})."),
    (rf"On the newest (\d+) days: {_P} \(95 % interval {_P}-{_P}, n = {_N}\) and {_P} \(95 % interval {_P}-{_P}, "
     rf"n = {_N}\)\. Not financial advice\.",
     lambda m: f"Na najnovijih {m[1]} dana: {m[2]} (95 % interval {m[3]}–{m[4]}, n = {_hn(m[5])}) i {m[6]} (95 % "
               f"interval {m[7]}–{m[8]}, n = {_hn(m[9])}). Nije financijski savjet."),
    (rf"In the past, on {_N} pump\.fun launches the model never saw, the top 1 % it scored at launch \({_N} launches\) "
     rf"bonded within 12 h in {_P} of cases \(95 % interval {_P}-{_P}\) and the top 5 % \({_N} launches\) in {_P} "
     rf"\({_P}-{_P}\), against {_P} of all launches \(AUC (\S+)\)\. So about (\d+) of 100 launches in its top 1 % did "
     rf"not bond\.",
     lambda m: f"U prošlosti, na {_hn(m[1])} pump.fun lansiranja koja model nije vidio, najboljih 1 % po njegovoj "
               f"procjeni pri lansiranju ({_hn(m[2])} lansiranja) bondalo je unutar 12 h u {m[3]} slučajeva (95 % "
               f"interval {m[4]}–{m[5]}), a najboljih 5 % ({_hn(m[6])} lansiranja) u {m[7]} ({m[8]}–{m[9]}), naspram "
               f"{m[10]} svih lansiranja (AUC {_hn(m[11])}). Dakle oko {m[12]} od 100 lansiranja iz njegovih "
               f"najboljih 1 % nije bondalo."),
    (r"On its latest test, on pump\.fun launches from (\S+) to (\S+), the model was no better than picking at "
     r"random\.",
     lambda m: f"Na zadnjem testu, na pump.fun lansiranjima od {m[1]} do {m[2]}, model nije bio bolji od nasumičnog "
               f"odabira."),
    (r"On its latest test, on pump\.fun launches from (\S+) to (\S+), the launches it scored highest \(its top 1 %\) "
     r"did not bond clearly more often than all launches\.",
     lambda m: f"Na zadnjem testu, na pump.fun lansiranjima od {m[1]} do {m[2]}, lansiranja koja je model ocijenio "
               f"najbolje (njegovih najboljih 1 %) nisu bondala jasno češće od svih lansiranja."),
    (rf"In the past, on {_N} pump\.fun launches the model never saw, its AUC was (\S+)\.",
     lambda m: f"U prošlosti, na {_hn(m[1])} pump.fun lansiranja koja model nije vidio, AUC je bio {_hn(m[2])}."),
    (rf"We measured {_N} combinations of an entry and one or two conditions; {_N} looked better or worse on the "
     rf"older months and only (\d+) held on the newest data\.",
     lambda m: f"Izmjerili smo {_hn(m[1])} kombinacija ulaza i jednog ili dva uvjeta; {_hn(m[2])} ih je na starijim "
               f"mjesecima izgledalo bolje ili lošije, a samo {m[3]} vrijedilo je i na najnovijim podacima."),
    # winners: why, spot, timeline, lookalikes
    (r"(\d+) influencer calls? before the entry, the first by @(\S+?)(?: at (.+))?\.",
     lambda m: f"{m[1]} {_calls_word(m[1])} influencera prije ulaza, prvi od @{m[2]}{_hr_at(m[3])}."),
    (r"A paid DexScreener order on (\S+), before the entry\.",
     lambda m: f"Plaćena DexScreener narudžba {m[1]}, prije ulaza."),
    (r"The creator had (\d+) earlier graduations? known at the entry, (\d+) of them dead by then\.",
     lambda m: f"Ranija bondanja kreatora poznata pri ulazu: {m[1]}, od toga mrtvih do tada: {m[2]}."),
    (r"Bonded \((.+?)\), market cap (.+) at graduation\.",
     lambda m: f"Bondao ({m[1]}), tržišna vrijednost {_hn(m[2])} pri bondanju."),
    (r"The tool recorded a (proposal|demo entry)(?: at (.+))?\.",
     lambda m: f"Alat je zabilježio {'prijedlog' if m[1] == 'proposal' else 'demo ulaz'}{_hr_at(m[2])}."),
    (r"Influencer call by @(\S+?)(?: at (.+))?\.", lambda m: f"Poziv influencera @{m[1]}{_hr_at(m[2])}."),
    (r"A tracked wallet (bought|sold)(?: (\S+) SOL)?\.",
     lambda m: f"Praćeni novčanik je {'kupio' if m[1] == 'bought' else 'prodao'}"
               + (f" {_hn(m[2])} SOL" if m[2] else "") + "."),
    (r"Paid DexScreener (.+)\.",
     lambda m: f"Plaćeno na DexScreeneru: {HR_PAID[m[1]]}." if m[1] in HR_PAID else None),
    (r"Rule entry, market cap (.+)\.", lambda m: f"Ulaz po pravilu, tržišna vrijednost {_hn(m[1])}."),
    (r"Entry at the tool's recommendation, market cap (.+)\.",
     lambda m: f"Ulaz pri preporuci alata, tržišna vrijednost {_hn(m[1])}."),
    (r"Plain entry \((.+); no rule held, so this token was picked afterwards for its move\), market cap (.+)\.",
     lambda m: (f"Običan ulaz (tokeni {_hr_entry(m[1])}; nijedno pravilo nije vrijedilo, pa je token odabran naknadno "
                f"zbog svog kretanja), tržišna vrijednost {_hn(m[2])}.") if _hr_entry(m[1]) else None),
    (r"Top: (\S+) from the entry, about (.+); the price 24 h after the entry (\S+), 7 days after (\S+)\.",
     lambda m: f"Vrh: {_hn(m[1])} od ulaza, oko {_hn(m[2])}; cijena 24 h nakon ulaza {_hn(m[3])}, 7 dana nakon "
               f"{_hn(m[4])}."),
    (r"Unlike (.+?) \(similar start, died\), it had: (.+)\.",
     lambda m: (f"Za razliku od {m[1]} (sličan početak, umro), imao je: {_hr_factors(m[2])}."
                if _hr_factors(m[2]) else None)),
    (r"same entry \((.+?)\) at (.+?), (\d+) h after bonding, graduated (\S+)(?:; also (.+))?",
     lambda m: (f"isti ulaz (tokeni {_hr_entry(m[1])}) pri {_hn(m[2])}, {m[3]} h nakon bondanja, bondao {m[4]}"
                + (f"; također: {_hr_factors(m[5])}" if m[5] else ""))
     if _hr_entry(m[1]) and (not m[5] or _hr_factors(m[5])) else None),
    (r"(?:died (\d+) h after the entry|died within 7 days); from the entry to the top (\S+); price 24 h after the "
     r"entry (\S+), 7 days after the entry (\S+)",
     lambda m: (f"umro {m[1]} h nakon ulaza" if m[1] else "umro unutar 7 dana")
               + f"; od ulaza do vrha {_hn(m[2])}; cijena 24 h nakon ulaza {_hn(m[3])}, 7 dana nakon ulaza {_hn(m[4])}"),
    # wallets
    (rf"Among the first (\d+) buyers of {_N} graduations \(seen (\S+) to (\S+)\): {_N} reached 2x their graduation "
     rf"price in their first week, {_N} died within it(?:; among the first buyers of {_N} of the winners on the "
     rf"Winners page)?\.",
     lambda m: f"Među prvih {m[1]} kupaca u {_hn(m[2])} bondanih tokena (viđeno od {m[3]} do {m[4]}): {_hn(m[5])} ih je u "
               f"prvom tjednu doseglo 2x cijene pri bondanju, {_hn(m[6])} ih je u tom tjednu umrlo"
               + (f"; među prvim kupcima {_hn(m[7])} pobjednika sa stranice Pobjednici" if m[7] else "") + "."),
    # collecting
    (rf"Collected for every new graduation from (\S+|the next deploy) \({_N} tokens so far\); used as a factor once a "
     rf"few months exist\.",
     lambda m: f"Skuplja se za svako novo bondanje od {'sljedećeg deploya' if m[1] == 'the next deploy' else m[1]} "
               f"(dosad {_hn(m[2])} tokena); kao uvjet koristi se kad se skupi nekoliko mjeseci."),
    (rf"Read for {_N} tokens so far, newest first, up to about {_N} a day\.",
     lambda m: f"Dosad pročitano za {_hn(m[1])} tokena, od najnovijih, do oko {_hn(m[2])} dnevno."),
    # method
    (rf"We followed {_N} graduated tokens from their bonding, with hourly prices and the tracker's death rule \(dead "
     rf"at 10 % of the graduation price or under 500 \$ traded in 24 h\)\.",
     lambda m: f"Pratili smo {_hn(m[1])} bondanih tokena od bondanja, sa satnim cijenama i trackerovim pravilom smrti "
               f"(mrtav pri 10 % cijene pri bondanju ili ispod 500 $ prometa u 24 h)."),
    (rf"Entries are moments anyone could have used: a fixed age after bonding, the first time the market cap reached "
     rf"a level, or a recommendation the tool recorded at the time \({_N} entries in all\)\.",
     lambda m: f"Ulazi su trenuci koje je svatko mogao iskoristiti: zadana dob nakon bondanja, prvi put kad je tržišna "
               f"vrijednost dosegla neku razinu ili preporuka koju je alat tada zabilježio (ukupno {_hn(m[1])} ulaza)."),
    (r"Rules were found on graduations before (\S+) and checked separately on the newer ones; only rules whose 95 % "
     r"interval held on the newer data feed the conclusions\.",
     lambda m: f"Pravila su pronađena na bondanjima prije {m[1]} i zasebno provjerena na novijima; zaključke pune samo "
               f"pravila čiji je 95 % interval vrijedio i na novijim podacima."),
    (rf"{_N} combinations were measured, {_N} looked different on the older months and {_N} held on the newer ones, so "
     rf"some of what looks strong is chance\. Not financial advice\.",
     lambda m: f"Izmjereno je {_hn(m[1])} kombinacija, {_hn(m[2])} ih je na starijim mjesecima izgledalo drukčije, a "
               f"{_hn(m[3])} ih je vrijedilo i na novijima, pa je dio onoga što izgleda snažno slučajnost. Nije "
               f"financijski savjet."),
    (r"Some sources stopped earlier \((.+)\); for later tokens those conditions are unknown and the tokens are left "
     r"out of them, never counted as \"no\"\.",
     lambda m: (f"Neki izvori su stali ranije ({_hr_sources(m[1])}); za kasnije tokene ti uvjeti nisu poznati i tokeni "
                f"se u njima izostavljaju, nikad se ne broje kao „ne”.") if _hr_sources(m[1]) else None),
    # mentions
    (rf"In the past, tokens mentioned in the free X feed before they first reached (\S+ \$) market cap went 2x before "
     rf"halving in {_P} of cases \(95 % interval {_P}-{_P}, n = {_N}\), against {_P} without a mention \({_P}-{_P}, "
     rf"n = {_N}\)\.",
     lambda m: f"U prošlosti su tokeni spomenuti u besplatnom X feedu prije prvog dosezanja tržišne vrijednosti od "
               f"{_hn(m[1])} dosegli 2x prije pada na pola u {m[2]} slučajeva (95 % interval {m[3]}–{m[4]}, "
               f"n = {_hn(m[5])}), naspram {m[6]} bez spominjanja ({m[7]}–{m[8]}, n = {_hn(m[9])})."),
    (rf"On the newest (\d+) days: {_P} \(n = {_N}\) against {_P} \(n = {_N}\)\.",
     lambda m: f"Na najnovijih {m[1]} dana: {m[2]} (n = {_hn(m[3])}) naspram {m[4]} (n = {_hn(m[5])})."),
    (r"Too few on the newest (\d+) days to check\.", lambda m: f"Na najnovijih {m[1]} dana premalo za provjeru."),
    (rf"Mentions are known for {_N} entries so far; too few to compare\.",
     lambda m: f"Spominjanja su dosad poznata za {_hn(m[1])} ulaza; premalo za usporedbu."),
    # before bonding signals
    (r"(.+) \((more|less) likely to bond\)",
     lambda m: (f"{HR_BOND[m[1]]} ({'veća' if m[2] == 'more' else 'manja'} vjerojatnost bondanja)"
                if m[1] in HR_BOND else None)),
)
HR_RX = tuple((re.compile(rx), fn) for rx, fn in HR_RX)


def _hr_entry(label):
    """Lane A's entry label ("still trading 1 h after bonding") as the Croatian clause after "tokeni", or None."""
    label = _s(label, 160)
    for rx, fmt in HR_ENTRY:
        m = rx.fullmatch(label)
        if m:
            return fmt.format(*(_hn(g) for g in m.groups()))
    return None


def _hr_factor(label):
    label = _s(label, 200)
    if label in HR_FACTOR:
        return HR_FACTOR[label]
    for rx, fn in HR_FACTOR_RX:
        m = rx.fullmatch(label)
        if m:
            return fn(m)
    return None


def _hr_factors(text):
    """"a; b" (lane A's conditions joined by "; ") in Croatian, or None when one is unknown."""
    out = [_hr_factor(x) for x in text.split("; ")]
    return "; ".join(out) if all(out) else None


def _hr_sources(text):
    out = []
    for part in text.split(", "):
        m = re.fullmatch(r"(.+) up to (\S+)", part)
        if not m or m[1] not in HR_SOURCE:
            return None
        out.append(f"{HR_SOURCE[m[1]]} do {m[2]}")
    return ", ".join(out)


def _hr_pint(x):
    """A rate as lane A writes it (longtail/hkanaliza._pct: one decimal under 1 %), the Croatian way."""
    if not _isnum(x):
        return None
    return (f"{x * 100:.1f} %" if 0 < x < 0.01 else f"{x * 100:.0f} %").replace(".", ",")


def _hr_who(r):
    """(tokens with their conditions, outcome) of a rule in Croatian, or None when a label is not known."""
    r = _d(r)
    e = _hr_entry(_d(r.get("entry")).get("label"))
    facs = [_hr_factor(_d(f).get("label")) for f in _l(r.get("factors"))]
    o = HR_OUTCOME.get(_s(_d(r.get("outcome")).get("label"), 120))
    if not e or not o or not all(facs):
        return None
    lp = _s(r.get("launchpad"), 30)
    who = ("" if lp in ("", "all") else lp + " ") + "tokeni " + e
    cond = (", uz uvjet: " if len(facs) == 1 else ", uz uvjete: ") + "; ".join(facs) + "," if facs else ""
    return who + cond, o


def _hr_rule(r):
    """A rule's sentence in Croatian, built from the rule's own fields (the same numbers as lane A's English text), or
    None when a label or a number is not known."""
    r = _d(r)
    wo = _hr_who(r)
    base = _d(r.get("base"))
    nums = [_hr_pint(r.get(k)) for k in ("rate", "lo", "hi")] + [_hr_pint(base.get("rate"))]
    if not wo or not all(nums) or not _isnum(r.get("n")) or not _isnum(base.get("n")):
        return None
    return (f"U prošlosti su {wo[0]} {wo[1]} u {nums[0]} slučajeva (n = {_num(r['n'], 'hr')}; 95 % interval "
            f"{nums[1]}–{nums[2]}), naspram {nums[3]} za sve takve tokene (n = {_num(base['n'], 'hr')}).")


def _hr_rule_newest(r):
    """9.12. (judge audit): a rule's sentence on the newest period (lane A's newest_text, the lead of its box) in
    Croatian from the rule's own fields, or None."""
    r = _d(r)
    m = re.match(r"On the newest (\d+) days, ", _s(r.get("newest_text")))
    w = _d(r.get("newest"))
    wo = _hr_who(r)
    rate, base = _hr_pint(w.get("rate")), _hr_pint(w.get("base_rate"))
    if not m or not wo or not rate or not base or not _isnum(w.get("n")):
        return None
    band = (f"; 95 % interval {_hr_pint(w['lo'])}–{_hr_pint(w['hi'])}" if _isnum(w.get("lo")) and _isnum(w.get("hi"))
            else "")
    bn = f" (n = {_num(w['base_n'], 'hr')})" if _isnum(w.get("base_n")) and w["base_n"] else ""
    return (f"Na najnovijih {m[1]} dana su {wo[0]} {wo[1]} u {rate} slučajeva (n = {_num(w['n'], 'hr')}{band}), "
            f"naspram {base} za sve takve tokene{bn}.")


def _rule_texts(d):
    """{a rule's sentence: the rule}, its text and (9.12., judge audit) its newest-period sentence."""
    out = {}
    for r in _l(_d(d).get("rules")):
        if isinstance(r, dict):
            for k in ("newest_text", "text"):
                if _s(r.get(k)):
                    out[_s(r.get(k))] = r
    return out


def _tr(lang, s, d=None, texts=None):
    """One sentence of lane A for the page's language: unchanged in English; in Croatian the translation of its
    template, else the sentence as it came."""
    if lang != "hr" or not s:
        return s
    texts = _rule_texts(d) if texts is None else texts
    if s in texts:
        r = texts[s]
        return (_hr_rule_newest(r) if s == _s(r.get("newest_text")) else _hr_rule(r)) or s
    if s.startswith(WEAK_EN):          # 9.12. (judge audit): a box's lead when the effect has weakened lately
        rest = s[len(WEAK_EN):]
        r = texts.get(rest[:1].upper() + rest[1:])
        h = _hr_rule_newest(r) if r else None
        return WEAK_HR + h[:1].lower() + h[1:] if h else s
    pre = "Same entry and conditions: "
    if s.startswith(pre):
        # 9.12. (verifier): the rest is a rule's text, its newest-period sentence or that sentence after "The effect
        # has weakened lately: " (a newest sentence was translated with the whole period's numbers)
        rest = s[len(pre):]
        h = _tr(lang, rest, d, texts)
        return "Isti ulaz i uvjeti: " + h if h and h != rest else s
    if s in HR_EXACT:
        return HR_EXACT[s]
    if s in HR_TITLE:
        return HR_TITLE[s]
    h = _hr_factor(s[0].lower() + s[1:-1]) if s.endswith(".") and len(s) > 2 else None
    if h:                       # a condition as a reason ("A first buyer whose ...")
        return h[0].upper() + h[1:] + "."
    for rx, fn in HR_RX:
        m = rx.fullmatch(s)
        if m:
            try:
                h = fn(m)
            except Exception:  # noqa: BLE001 - a sentence that does not translate stays as it came
                h = None
            if h:
                return re.sub(r"(\d)\.(\d+ %)", r"\1,\2", h)   # a percentage with a decimal ("0.2 %"): "0,2 %"
    # several of lane A's sentences in one text (the mentions comparison): each one, or the text as it came
    parts = re.split(r"(?<=\.) (?=[A-Z])", s)
    if len(parts) > 1:
        out = [_tr(lang, p, d, texts) for p in parts]
        if all(o != p for o, p in zip(out, parts)):
            return " ".join(out)
    return s


# ---------- blocks ----------------------------------------------------------------------------------------------------

def _rules_by_id(d):
    return {_s(r.get("id")): r for r in _l(d.get("rules")) if isinstance(r, dict) and _s(r.get("id"))}


def _rule_anchor(rid):
    """The id of a rule's row in the rules table ("rule-<id>"), or "" for an id that is not plain. 9.12. (review):
    lane HK-ANALIZA's ids look like "mcap_250k.pump.fun.calls1+good_caller.x2_before_half" (dots, "+", often longer
    than 40), all valid in an HTML id and a URL fragment."""
    rid = _s(rid, 160)
    return f"rule-{rid}" if re.fullmatch(r"[A-Za-z0-9_.+-]{1,160}", rid) else ""


def boxes_html(lang, d, short=False, skip=None):
    """The yellow boxes (3-6 in the cache): kind, title, 2-3 lines with numbers and n. short: title and first line, no
    address. skip: the index of a box not shown (the overview's headline box). "" without boxes."""
    t = T[lang]
    out = []
    texts = _rule_texts(d) if lang == "hr" else {}
    bb_old = None   # 9.12. (review): an older cache's before-bonding box, titled "Before bonding" without the verdict
    for i, b in enumerate(_l(_d(d).get("boxes"))[:8]):
        if not isinstance(b, dict) or i == skip:
            continue
        raw_title = _s(b.get("title"), 160)
        title = _tr(lang, TITLE_NOW.get(raw_title, raw_title), d, texts)
        # 9.12. (judge audit): lines up to MAX_TEXT (a lead with two long conditions is over 400 characters)
        src = [x for x in (_s(y) for y in _l(b.get("lines"))) if x]
        keep = _short_lines(src) if short else src[:4]
        lines = [_tr(lang, x, d, texts) for x in keep]
        if _s(b.get("kind")) == "before_bonding" and _s(b.get("title"), 160) == "Before bonding":
            bb_old = _bb_verdict(lang, _d(d).get("before_bonding")) if bb_old is None else bb_old
            if bb_old:
                title, lines = t["bb_h_none"], [bb_old] + lines
        if short:
            title, lines = _no_addr(title), [x for x in map(_no_addr, lines) if x]
        if not title and not lines:
            continue
        kind = t["kind"].get(_s(b.get("kind")), "")
        # 14.12. (judge check): every box of measured percentages says "Not financial advice" inside the box (the
        # short form of the "Avoid" and "Wait" boxes had it only under the whole section)
        nfa = ""
        if _s(b.get("kind")) in NUMBER_BOXES and lines and not any(
                "financial advice" in x.lower() or "financijski savjet" in x.lower() for x in lines):
            nfa = f"<p class=hk-note>{esc(t['nfa_short'])}</p>"
        refs = ""
        if not short:   # the rules behind the box, linked to their rows in the table below
            known = _rules_by_id(d)
            ids = [a for a in (_rule_anchor(x) for x in _l(b.get("rule_ids")) if _s(x) in known) if a]
            if ids:
                refs = "<p>" + " · ".join(f"<a href=#{a}>{esc(t['rule_ref'].format(n=i + 1))}</a>"
                                         for i, a in enumerate(ids[:4])) + "</p>"
        out.append("<div class=hk-box>" + (f"<span class=k>{esc(kind)}</span>" if kind else "")
                   + (f"<h3>{esc(title)}</h3>" if title else "") + "".join(f"<p>{esc(x)}</p>" for x in lines)
                   + nfa + refs + "</div>")
    return f"<div class=hk-boxes>{''.join(out)}</div>" if out else ""


def _headline_box(d):
    """9.12. (judge audit): the index of the first box built on a rule that held (its first line is the main finding:
    the overview's headline was another rule than the first yellow box), or None."""
    held = {_s(r.get("id")) for r in _l(_d(d).get("rules")) if isinstance(r, dict) and r.get("held") is True}
    for i, b in enumerate(_l(_d(d).get("boxes"))[:8]):
        if isinstance(b, dict) and any(_s(x) in held for x in _l(b.get("rule_ids"))) and \
                next((x for x in (_s(y) for y in _l(b.get("lines"))) if x), ""):
            return i
    return None


def main_finding(lang, d):
    """One sentence: the first line of the first box built on a rule that held (the newest period's rate first), else
    the text of the first rule that held (None without the cache)."""
    if not d:
        return None
    i = _headline_box(d)
    if i is not None:
        line = next(x for x in (_s(y) for y in _l(d["boxes"][i].get("lines"))) if x)
        return _tr(lang, line, d)
    for r in _l(d.get("rules")):
        if isinstance(r, dict) and r.get("held") is True and _s(r.get("text")):
            return (_hr_rule(r) if lang == "hr" else None) or _s(r.get("text"))
    return ""


def overview_finding(lang, d):
    """/hackathon block 1: the main finding and the boxes in short form, with the link to "What to do now". The box
    the main finding comes from is not repeated under it (it would read the same); "What to do now" keeps it."""
    t = T[lang]
    head = f"<h2 id=finding class=s>{esc(t['finding_h'])}</h2>"
    if not d:
        return head + _measuring(lang)
    f = _no_addr(main_finding(lang, d) or "")
    # 9.12. (second review): "no rule held" only once rules were measured; before that, being measured
    measured = bool(_l(d.get("rules"))) or (_isnum(d.get("tried")) and d["tried"] > 0)
    lead = (f"<p class=hk-lede>{esc(f)}</p>" if f else f"<p>{esc(t['finding_none'])}</p>" if measured
            else _measuring(lang))
    hb = _headline_box(d) if f else None
    if hb is not None:   # the headline box's other short-form lines (what "weakened" compares with, still trading)
        more = _short_lines([x for x in (_s(y) for y in _l(d["boxes"][hb].get("lines"))) if x])[1:]
        lead += "".join(f"<p class=hk-note>{esc(_no_addr(_tr(lang, x, d)))}</p>" for x in more[:2])
    boxes = boxes_html(lang, d, short=True, skip=hb)
    # 14.12. (HK-PRIJAVA): the credit under the finding and its boxes, once rules were measured (a cache from before
    # the first graduations carries one box that only says so: no data, no credit)
    credit = _credit(lang) if measured and (f or boxes) else ""
    return (head + lead + boxes + credit + _block(tested_line, lang, d) + _en_note(lang, d)
            + f"<p class=hk-more><a href=\"{path_of('what', lang)}\">{esc(t['what_more'])}</a> · "
              f"{esc(t['nfa_short'])}</p>")


def _entry_label(lang, e):
    """"tool's recommendation, recorded <time>" only for one the tool recorded (kind tool with its time), else
    "rule entry"."""
    t = T[lang]
    e = _d(e)
    # 9.12. (review): lane HK-ANALIZA's ts of a tool entry is the first candle after the recommendation; the time the
    # tool recorded it is recorded_ts (outside the contract, optional): that one is "recorded"
    rec = e.get("recorded_ts") if _isnum(e.get("recorded_ts")) and e["recorded_ts"] > 0 else e.get("ts")
    if _s(e.get("kind")) == "tool" and _isnum(rec) and rec > 0:
        return t["e_tool_at"].format(t=_stamp(rec) + " UTC"), True
    return t["e_rule"], False


def _winners(d):
    """The winners that have a page (a plain slug, each once: a card never opens another winner's page); the others
    are not shown."""
    out, seen = [], set()
    for w in _l(_d(d).get("winners")):
        sl = _slug(w) if isinstance(w, dict) else ""
        if sl and sl not in seen:
            seen.add(sl)
            out.append(w)
    return out


def _slug(w):
    """The winner's page slug: the cache's when it is plain, else its ASCII letters and digits (lane HK-ANALIZA builds
    "<symbol>-<pool[:6]>", and a symbol like 狗狗 would leave the winner without a page); "" without any."""
    s = _s(w.get("slug"), 80)
    if SLUG.fullmatch(s):
        return s
    s = re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9-]", "", s.lower())).strip("-")[:80]
    return s if SLUG.fullmatch(s) else ""


def _name(w):
    return _s(w.get("symbol"), 40) or _s(w.get("name"), 60) or "?"


def _after_line(lang, w):
    """"24 h after entry 0.8× · 7 d after entry 1.4×": always next to the multiple to the top."""
    t = T[lang]
    a = _d(w.get("after"))
    return f"{t['h24']}: {_x(a.get('h24_x'), lang)} · {t['d7']}: {_x(a.get('d7_x'), lang)}"


def winner_card(lang, w, teaser=False):
    t = T[lang]
    name = _name(w)
    slug = _slug(w)
    label, tool = _entry_label(lang, w.get("entry"))
    top = _d(w.get("top"))
    e_word = t["top_gen"]["tool" if tool else "rule"]   # 9.12. (second review): HR "od preporuke alata do vrha"
    why = [_s(x, 300) for x in _l(w.get("why"))]
    why = _tr(lang, next((x for x in why if x), ""))
    grad = t["launched"].format(d=_date(w["graduated_ts"], lang)) if _isnum(w.get("graduated_ts")) else ""
    meta = " · ".join(x for x in (_s(w.get("launchpad"), 30), grad, label) if x)
    if teaser:
        name, why, meta = _no_addr(name) or "?", _no_addr(why), _no_addr(meta)
    link = f"<p><a class=hkp-o href=\"{winner_path(slug, lang)}\">{esc(t['open'])}</a></p>" if slug else ""
    return (f"<div class=hkp-card><h3>{esc(name)}</h3><p class=hkp-m>{esc(meta)}</p>"
            f"<p class=hkp-x>{esc(_x(top.get('x_from_entry'), lang))}</p>"
            f"<p class=hkp-m>{esc(t['to_top'].format(e=e_word))}</p><p>{esc(_after_line(lang, w))}</p>"
            + (f"<p>{esc(why)}</p>" if why else "") + link + "</div>")


def overview_winners(lang, d, k=3):
    """/hackathon block 3: three winners (no address) and the link to all of them."""
    t = T[lang]
    head = f"<h2 id=winners class=s>{esc(t['win_teaser_h'])}</h2>"
    ws = [w for w in _winners(d) if _isnum(_d(w.get("top")).get("x_from_entry"))] if d else []
    if not ws:
        return head + _measuring(lang)
    cards = "".join(winner_card(lang, w, teaser=True) for w in ws[:k])
    return (head + f"<p class=hk-note>{esc(t['win_lead'])}</p><div class=hkp-cards>{cards}</div>{_credit(lang)}"
            f"<p class=hk-more><a href=\"{path_of('winners', lang)}\">{esc(t['win_all'])}</a></p>")


# ---------- pages -----------------------------------------------------------------------------------------------------

def _rule_row(lang, r):
    t = T[lang]
    e = _d(r.get("entry"))
    entry = _s(e.get("label"), 160) or "–"
    if lang == "hr" and _hr_entry(entry):
        entry = "Tokeni " + _hr_entry(entry)
    elif lang == "en" and entry[0].islower():   # 9.12. (second review): lane A's label is a fragment ("that first ...")
        entry = "Tokens " + entry
    lp = _s(r.get("launchpad"), 30)
    if lp:   # 9.12. (second review): lane HK-ANALIZA's "all" is every launchpad
        entry += f" ({t['lp_all'] if lp == 'all' else lp})"
    facs = []
    for f in _l(r.get("factors"))[:8]:
        f = _d(f)
        lab, val = _s(f.get("label"), 200), _s(f.get("value"), 60)
        if lang == "hr":
            lab = _hr_factor(lab) or lab
        if lab:
            facs.append(f"{lab}: {val}" if val else lab)
    out_l = _s(_d(r.get("outcome")).get("label"), 120) or "–"
    if lang == "hr":
        out_l = HR_OUTCOME_CELL.get(out_l, out_l)
    base = _d(r.get("base"))
    base_s = _pct(base.get("rate"), lang) + (f" (n = {_num(base.get('n'), lang)})" if _isnum(base.get("n")) else "")
    old, new = _d(r.get("older")), _d(r.get("newest"))
    split = (f"{_band(old, lang)} (n = {_num(old.get('n'), lang)}) → {_band(new, lang)} "
             f"(n = {_num(new.get('n'), lang)})")
    held = t["yes"] if r.get("held") is True else t["no"]
    et = _d(r.get("entry_to_top"))
    top = f"{_x(et.get('median'), lang)} · {_x(et.get('p75'), lang)}"
    af = _d(r.get("after"))
    after = f"{_x(af.get('h24_median'), lang)} · {_x(af.get('d7_median'), lang)}"
    cells = [esc(entry), esc("; ".join(facs) or "–"), esc(out_l)]
    rid = _rule_anchor(r.get("id"))
    return (f"<tr{' id=' + rid if rid else ''}>" + "".join(f"<td>{c}</td>" for c in cells)
            + f"<td class=n>{_num(r.get('n'), lang)}</td><td class=n>{esc(_band(r, lang))}</td>"
              f"<td class=n>{esc(base_s)}</td><td class=n>{esc(split)}</td><td>{esc(held)}</td>"
              f"<td class=n>{esc(top)}</td><td class=n>{esc(after)}</td></tr>")


def _rules_table(lang, d):
    t = T[lang]
    rules = [r for r in _l(d.get("rules")) if isinstance(r, dict)]
    if not rules:
        return ""
    rules.sort(key=lambda r: r.get("held") is not True)   # the ones that held first, otherwise in the cache's order
    head = [(t["c_entry"], 0), (t["c_factors"], 0), (t["c_outcome"], 0), (t["c_n"], 1), (t["c_rate"], 1),
            (t["c_base"], 1), (t["c_split"], 1), (t["c_held"], 0), (t["c_top"], 1), (t["c_after"], 1)]
    return (f"<h2 id=rules class=s>{esc(t['rules_h'])}</h2><p class=hk-note>{esc(t['rules_p'])}</p>"
            + _tw(head, [_rule_row(lang, r) for r in rules]) + _credit(lang))


def _window_line(lang, d):
    # 9.12. (HK-B): lane A also stamps when the cache was computed; optional, outside the contract.
    w = _d(d.get("window"))
    parts = []
    if _isnum(w.get("from")) and _isnum(w.get("to")):
        lps = ", ".join(x for x in (_s(v, 30) for v in _l(w.get("launchpads"))) if x) or "–"
        parts.append(T[lang]["window"].format(a=_date(w["from"], lang), b=_date(w["to"], lang),
                                              n=_num(w.get("n_graduations"), lang), lp=lps))
    if _gm(d.get("computed")):
        parts.append(T[lang]["computed"].format(t=_stamp(d["computed"])))
    return f"<p class=hk-note>{esc(' '.join(parts))}</p>" if parts else ""


def _method(lang, d):
    t = T[lang]
    out = []
    if _isnum(d.get("tried")) and d["tried"] > 0:
        out.append(f"<p>{esc(t['tried'].format(n=_num(d['tried'], lang)))}</p>")
    ms = [_tr(lang, x, d) for x in (_s(m) for m in _l(d.get("method"))) if x]
    if ms:
        out.append("<ul>" + "".join(f"<li>{esc(m)}</li>" for m in ms) + "</ul>")
    rows = []
    for i in _l(d.get("inventory")):
        i = _d(i)
        if not _s(i.get("source")):
            continue
        period = (f"{_date(i.get('from_ts'), lang)} – {_date(i.get('to_ts'), lang)}"
                  if _isnum(i.get("from_ts")) and _isnum(i.get("to_ts")) else "–")
        src = _s(i.get("source"), 80)
        src = HR_INV_SOURCE.get(src, src) if lang == "hr" else src
        rows.append(f"<tr><td>{esc(src)}</td><td>{esc(_tr(lang, _s(i.get('what'), 300)))}</td>"
                    f"<td class=n>{_num(i.get('rows'), lang)}</td><td>{esc(period)}</td></tr>")
    if rows:
        out.append(f"<h3>{esc(t['inv_h'])}</h3>" + _tw([(t["inv_src"], 0), (t["inv_what"], 0), (t["inv_rows"], 1),
                                                         (t["inv_period"], 0)], rows))
    return (f"<h2 id=method class=s>{esc(t['method_h'])}</h2>" + "".join(out)) if out else ""


def _social(lang, d):
    t = T[lang]
    s = _d(d.get("social"))
    rows = []
    for r in _l(s.get("rows"))[:50]:
        r = _d(r)
        if not (_s(r.get("symbol")) or _s(r.get("token"))):
            continue
        # 9.12. (integration, judge read): lane HK-ANALIZA's rows are the winners; each links to its page
        sym, slug = esc(_s(r.get("symbol"), 40) or "?"), _slug(r) if _s(r.get("slug")) else ""
        cell = f"<a href=\"{winner_path(slug, lang)}\">{sym}</a>" if slug else sym
        rows.append(f"<tr><td>{cell}</td><td class=n>{_num(r.get('mentions_before_entry'), lang)}</td></tr>")
    text = _tr(lang, _s(s.get("text")), d)
    if not text and not rows:
        return ""
    return (f"<h2 id=social class=s>{esc(t['social_h'])}</h2>" + (f"<p>{esc(text)}</p>" if text else "")
            + (f"<p class=hk-note>{esc(t['social_rows'])}</p>" if rows else "")
            + _tw([(t["social_tok"], 0), (t["social_n"], 1)], rows))


def _bb_reliable(b):
    """9.12. (judges): lane HK-ANALIZA's "reliable"; for an older cache without it, the same test on its numbers (AUC
    under 0.55, or the top 1 %'s interval reaching down to the base rate: no better than chance); None when unknown."""
    if isinstance(b.get("reliable"), bool):
        return b["reliable"]
    if not _isnum(b.get("auc")):
        return None
    lo, base = b.get("top1_lo"), b.get("base_rate")
    return b["auc"] >= BOND_AUC_MIN and not (_isnum(lo) and _isnum(base) and lo <= base)


def _bb_signal(lang, s, none):
    """One of the model's signals; with no reliable signal its direction is what the model counts, not a finding."""
    m = re.fullmatch(r"(.+) \((more|less) likely to bond\)", s)
    if not none or not m:
        return _tr(lang, s)
    name = (HR_BOND.get(m[1]) or m[1]) if lang == "hr" else m[1]
    return f"{name} ({T[lang]['bb_dir'][m[2]]})"


def _bb_verdict(lang, b):
    """The page's own sentence that the bonding model gave no reliable signal on its latest test, or "" when it did
    (or it is unknown)."""
    t, b = T[lang], _d(b)
    if _bb_reliable(b) is not False:
        return ""
    span = (t["bb_span"].format(a=_date(b["from_ts"], lang), b=_date(b["to_ts"], lang))
            if _gm(b.get("from_ts")) and _gm(b.get("to_ts")) else "")
    top = _isnum(b.get("auc")) and b["auc"] >= BOND_AUC_MIN   # ranks better than chance: the top 1 % failed
    return t["bb_none_top" if top else "bb_none"].format(span=span)


def _before_bonding(lang, d):
    t = T[lang]
    b = _d(d.get("before_bonding"))
    out = []
    verdict = _bb_verdict(lang, b)
    none = bool(verdict)
    if none:
        out.append(f"<p>{esc(verdict)}</p>")
    if _s(b.get("text")):
        out.append(f"<p>{esc(_tr(lang, _s(b.get('text')), d))}</p>")
    if _isnum(b.get("n")) and _isnum(b.get("auc")):
        auc = _dec(b["auc"], 2, lang)

        def grp(k):   # 9.12. (integration): lane A's group size and interval (optional fields) next to the share
            out_ = _band({"rate": b.get(f"top{k}_precision"), "lo": b.get(f"top{k}_lo"), "hi": b.get(f"top{k}_hi")},
                         lang)
            return out_ + (f", n = {_num(b[f'top{k}_n'], lang)}" if _isnum(b.get(f"top{k}_n")) else "")
        out.append(f"<p class=hk-note>{esc(t['bb_line'].format(n=_num(b['n'], lang), b=_pct(b.get('base_rate'), lang), auc=auc, p1=grp(1), p5=grp(5)))}"
                   "</p>")
    sig = [_bb_signal(lang, x, none) for x in (_s(s, 200) for s in _l(b.get("signals"))) if x]
    if sig:
        out.append(f"<p>{esc(t['bb_sig_none' if none else 'bb_sig'])}</p><ul>"
                   + "".join(f"<li>{esc(x)}</li>" for x in sig) + "</ul>")
    return (f"<h2 id=before-bonding class=s>{esc(t['bb_h_none' if none else 'bb_h'])}</h2>" + "".join(out)
            if out else "")


# ---------- what made no clear difference (9.12., judges) -------------------------------------------------------------

def _day(s, lang):
    """A day as lane HK-ANALIZA writes it ("2026-12-08") in the page's language, or the text as it came."""
    try:
        return _date(calendar.timegm(time.strptime(s, "%Y-%m-%d")), lang)
    except (TypeError, ValueError, OverflowError):
        return s


def _src_note(lang, src):
    """Which graduations a source covers (and since when its collection is paused), or how many tokens' paid orders
    were read: for a condition with too few tokens. "" when unknown."""
    t, src = T[lang], _d(src)
    what = _s(src.get("what"), 60)
    if what == "paid DexScreener orders":
        return t["src_dex"].format(n=_num(src.get("read"), lang)) if _isnum(src.get("read")) else ""
    tpl = t["src"].get(what)
    if not tpl or not (_gm(src.get("from_ts")) and _gm(src.get("to_ts"))):
        return ""
    n = src.get("n")
    if _isnum(n) and n > 0 and what in t["src_n"]:   # 10.12.: a newer cache says how many graduations
        tpl = t["src_n"][what]
    out = tpl.format(a=_date(src["from_ts"], lang), b=_date(src["to_ts"], lang), n=_num(n, lang))
    ps = _s(src.get("paused_since"), 20)
    if ps:
        out += t["src_paused"].format(d=_day(ps, lang))
    return out.rstrip(".") + "."


def _entry_cell(lang, label):
    label = _s(label, 160)
    if not label:
        return "–"
    if lang == "hr" and _hr_entry(label):
        return "Tokeni " + _hr_entry(label)
    return "Tokens " + label if lang == "en" and label[0].islower() else label


def _tested_rows(d):
    return [r for r in _l(_d(d).get("tested")) if isinstance(r, dict) and _s(r.get("label"))
            and _s(r.get("status")) in ("no_difference", "higher", "lower", "too_few")]


def _small(r):
    """9.12. (review): "higher" / "lower" when a measured condition's interval is clear of the base rate but under
    LIFT_MIN (lane HK-ANALIZA's "small"; a row without the field is judged on its own numbers), else None."""
    if "small" in r:
        return r["small"] if r["small"] in ("higher", "lower") else None
    lo, hi, b = r.get("lo"), r.get("hi"), _d(r.get("base")).get("rate")
    if not (_isnum(lo) and _isnum(hi) and _isnum(b)):
        return None
    return "higher" if lo > b else "lower" if hi < b else None


def _tested_row(lang, r, nd):
    t = T[lang]
    lab = _s(r.get("label"), 200)
    cond = (_hr_factor(lab) or lab) if lang == "hr" else lab
    out_l = _s(_d(r.get("outcome")).get("label"), 120) or "–"
    if lang == "hr":
        out_l = HR_OUTCOME_CELL.get(out_l, out_l)
    st, n = _s(r.get("status")), r.get("n")
    nn = f"n = {_num(n, lang)}" if _isnum(n) else ""
    with_ = (f"{_band(r, lang)}, {nn}" if nn else _band(r, lang)) if _isnum(r.get("rate")) else (nn or "–")
    base = _d(r.get("base"))
    all_ = (_pct(base["rate"], lang) + (f", n = {_num(base.get('n'), lang)}" if _isnum(base.get("n")) else "")
            if _isnum(base.get("rate")) else "–")
    if st == "no_difference":
        sm = _small(r)
        verdict = t["v_small"][sm].format(lift=_dec(LIFT_MIN, 1, lang)) if sm else t["v_none"]
    elif st in ("higher", "lower"):
        held = r.get("held")
        verdict = t["v_dir"][st] + ("; " + t["v_held"].format(nd=nd) if held is True else
                                    "; " + t["v_notheld"].format(nd=nd) if held is False else "")
    else:
        verdict = (t["v_few_wo"].format(n=_num(r["n_without"], lang)) if _isnum(r.get("n_without")) else
                   t["v_few"].format(n=_num(n, lang)))
        note = _src_note(lang, r.get("source"))
        verdict += (" " + note) if note else ""
    cells = [cond[:1].upper() + cond[1:], _entry_cell(lang, _d(r.get("entry")).get("label")), out_l]
    return ("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in cells) + f"<td class=n>{esc(with_)}</td>"
            f"<td class=n>{esc(all_)}</td><td>{esc(verdict)}</td></tr>")


def tested_html(lang, d):
    """What to do now, after the boxes: the conditions that were measured and made no clear difference (or had too
    few tokens), one row each, with n and interval. "" without lane HK-ANALIZA's "tested" (an older cache)."""
    t = T[lang]
    rows = _tested_rows(d)
    if not rows:
        return ""
    nd = _d(d.get("window")).get("newest_days")
    nd = _num(nd, lang) if _isnum(nd) and nd > 0 else "30"
    head = [(t["c_cond"], 0), (t["c_entry"], 0), (t["c_outcome"], 0), (t["c_with"], 1), (t["c_all"], 1),
            (t["c_verdict"], 0)]
    p2 = (" " + t["tested_p2"]) if any(_s(r.get("status")) in ("higher", "lower") for r in rows) else ""
    return (f"<h2 id=tested class=s>{esc(t['tested_h'])}</h2><p class=hk-note>{esc(t['tested_p'] + p2)}</p>"
            + _tw(head, [_tested_row(lang, r, nd) for r in rows]) + _credit(lang))


def tested_line(lang, d):
    """The overview, under the boxes: one line naming the conditions that made no clear difference, linked to their
    table on What to do now; "" when none did (or an older cache)."""
    t = T[lang]
    # 9.12. (review): a condition inside a rule that held (with another one, or on one launchpad) feeds a box, so the
    # line does not call it "no clear difference" next to that box
    in_held = {_s(f.get("key"), 40) for r in _l(_d(d).get("rules")) if isinstance(r, dict) and r.get("held") is True
               for f in _l(r.get("factors")) if isinstance(f, dict)}
    if in_held & {"calls2", "good_caller"}:   # "influencer calls" would cover the narrower one that held
        in_held.add("calls1")
    keys = [_s(r.get("key"), 40) for r in _tested_rows(d) if _s(r.get("status")) == "no_difference"
            and not _small(r) and _s(r.get("key"), 40) not in in_held]
    if "calls1" in keys:   # "influencer calls" already covers the narrower call conditions
        keys = [k for k in keys if k not in ("calls2", "good_caller")]
    names = []
    for k in keys:
        nm = SHORT[lang].get(k)
        if nm and nm not in names:
            names.append(nm)
    if not names:
        return ""
    shown, more = names[:SHORT_MAX], len(names) - SHORT_MAX
    if more > 0:
        w = (("uvjet" if more % 10 == 1 and more % 100 != 11 else "uvjeta") if lang == "hr" else
             "condition" if more == 1 else "conditions")
        shown.append(t["tested_more"].format(k=more, w=w))
    txt = shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + t["tested_and"] + shown[-1]
    if lang == "en":
        txt = txt[:1].upper() + txt[1:]
    a, b = t["tested_line"].split("{link}", 1)
    link = f"<a href=\"{path_of('what', lang)}#tested\">{esc(t['tested_link'])}</a>"
    return f"<p class=hk-note>{esc(a.format(names=txt))}{link}{esc(b)}</p>"


def collecting_html(lang, d):
    t = T[lang]
    items = []
    for c in _l(_d(d).get("collecting")):
        c = _d(c)
        # 9.12. (integration, judge read): what is collected, then lane A's sentence (it showed only the sentence)
        what, text = _tr(lang, _s(c.get("what"), 200)), _tr(lang, _s(c.get("text")))
        if not (what or text):
            continue
        since = f" ({t['coll_since'].format(d=_date(c['since_ts'], lang))})" if _isnum(c.get("since_ts")) else ""
        body = f"<b>{esc(what)}</b>: {esc(text)}" if what and text else esc(what or text)
        items.append(f"<li>{body}{esc(since)}</li>")
    return (f"<h2 id=collecting class=s>{esc(t['coll_h'])}</h2><ul>{''.join(items)}</ul>") if items else ""


def render_what(lang, d):
    t = T[lang]
    out = [f"<section class=ph1><h1>{esc(t['what_h1'])}</h1><p class=hkp-lead>{esc(t['what_lead'])}</p>"
           f"{_nfa(lang)}{_en_note(lang, d)}</section>"]
    if not d:
        return "".join(out) + _measuring(lang)
    out.append(_window_line(lang, d))
    boxes = boxes_html(lang, d)
    # 14.12. (HK-PRIJAVA): the credit under the boxes, once rules were measured (as on the overview)
    measured = bool(_l(d.get("rules"))) or (_isnum(d.get("tried")) and d["tried"] > 0)
    out.append(boxes + (_credit(lang) if measured else "") if boxes else _measuring(lang))
    for fn in (tested_html, _rules_table, _before_bonding, _social, _method, collecting_html):
        out.append(_block(fn, lang, d))
    out.append(_nfa(lang, short=True))
    return "".join(out)


def render_winners(lang, d):
    t = T[lang]
    out = [f"<section class=ph1><h1>{esc(t['win_h1'])}</h1><p class=hkp-lead>{esc(t['win_lead'])}</p>"
           f"{_nfa(lang)}{_en_note(lang, d)}</section>"]
    ws = _winners(d) if d else []
    if not ws:
        return "".join(out) + _measuring(lang)
    out.append("<div class=hkp-cards>" + "".join(_block(winner_card, lang, w) for w in ws) + "</div>")
    out.append(_credit(lang))   # 14.12. (HK-PRIJAVA): the multiples come from CoinGecko's candles
    out.append(_nfa(lang, short=True))
    return "".join(out)


def find_winner(d, slug):
    for w in _winners(d):
        if _slug(w) and _slug(w) == slug:
            return w
    return None


def _rule_named(lang, d, e):
    """9.12. (second review): a rule entry with its label ("tokens that first reached 250k $ market cap", lane
    HK-ANALIZA's entry.source) and a link to its row on "What to do now" when the rule is in the table. (text, html)."""
    t = T[lang]
    rid = _s(e.get("rule_id"), 160)
    rule = _rules_by_id(_d(d)).get(rid) if rid else None
    src = _s(_d(_d(rule).get("entry")).get("label"), 160) or _s(e.get("source"), 160)
    if src.lower() in ("rule", "rule entry", "tool", T["en"]["e_rule"]):   # a kind, not a label (lane A's SAMPLE)
        src = ""
    if lang == "hr" and _hr_entry(src):
        src = "tokeni " + _hr_entry(src)
    if src and src[0].islower() and lang == "en" and not src.startswith("tokens "):
        src = "tokens " + src
    a = _rule_anchor(rid) if rule else ""
    link = f' <a href="{path_of("what", lang)}#{a}">{esc(t["rule_link"])}</a>' if a else ""
    return (f": {src}" if src else ""), link


def _facts(lang, w, d=None):
    t = T[lang]
    e, top, a = _d(w.get("entry")), _d(w.get("top")), _d(w.get("after"))
    label, _tool = _entry_label(lang, e)
    named, link = ("", "") if _tool else _rule_named(lang, d, e)
    entry = label + named + (f" · {_stamp(e.get('ts'))} UTC" if _isnum(e.get("ts")) and not _tool else "")
    if _tool and _isnum(e.get("recorded_ts")) and _isnum(e.get("ts")) and _stamp(e["ts"]) != _stamp(e["recorded_ts"]):
        entry += " · " + t["entry_at"].format(t=_stamp(e["ts"]) + " UTC")   # the candle the multiples start from
    if _isnum(e.get("mcap")):
        entry += f" · {_usd(e['mcap'], lang)}"
    top_s = _x(top.get("x_from_entry"), lang)
    if _isnum(top.get("ts")):
        top_s += f" · {_stamp(top['ts'])} UTC"
    if _isnum(top.get("mcap")):
        top_s += f" · {_usd(top['mcap'], lang)}"
    after = _after_line(lang, w) + (f" · {t['now_x']}: {_x(a.get('now_x'), lang)}" if _isnum(a.get("now_x")) else "")
    rows = [(t["f_lp"], esc(_s(w.get("launchpad"), 30) or "–")),
            (t["f_grad"], esc(_stamp(w.get("graduated_ts")) + " UTC" if _isnum(w.get("graduated_ts")) else "–")),
            (t["f_fdv"], esc(_usd(w.get("fdv_grad"), lang))),
            (t["f_entry"], esc(entry) + link), (t["f_top"], esc(top_s)), (t["f_after"], esc(after))]
    tok = w.get("token")
    if _is_addr(tok):
        rows.insert(0, (t["f_token"], f'<a href="https://solscan.io/token/{tok}" rel="nofollow noopener" '
                                      f'target=_blank><code>{tok}</code></a>'))
    dl = "".join(f"<dt>{esc(k)}</dt><dd>{v}</dd>" for k, v in rows)
    return f"<h2 id=facts class=s>{esc(t['w_facts'])}</h2><dl class=hkp-dl>{dl}</dl>{_credit(lang)}"


def _list_block(sid, title, items):
    items = [x for x in (_s(i) for i in items) if x]
    return f"<h2 id={sid} class=s>{esc(title)}</h2><ul>{''.join(f'<li>{esc(x)}</li>' for x in items)}</ul>" \
        if items else ""


def _timeline(lang, w):
    items = []
    for e in sorted((_d(x) for x in _l(w.get("timeline"))), key=lambda x: x.get("ts") if _isnum(x.get("ts")) else 0):
        text = _tr(lang, _s(e.get("text"), 300))
        if not text:
            continue
        items.append(f"<li><time>{esc(_stamp(e.get('ts')))}</time>{esc(text)}</li>")
    return (f"<h2 id=timeline class=s>{esc(T[lang]['w_tl'])} (UTC)</h2><ol class=hkp-tl>{''.join(items)}</ol>"
            if items else "")


def _first_buyers(lang, w):
    t = T[lang]
    rows = []
    for b in _l(w.get("first_buyers")):
        b = _d(b)
        link = wallet_link(b.get("wallet"))
        if not link:
            continue
        p = _d(b.get("prior"))
        rows.append(f"<tr><td>{link}</td><td class=n>{esc(_stamp(b.get('ts')))}</td>"
                    f"<td class=n>{_num(p.get('n'), lang)}</td><td class=n>{_num(p.get('x2'), lang)}</td>"
                    f"<td class=n>{_num(p.get('dead'), lang)}</td>"
                    f"<td>{esc(t['yes'] if b.get('tracked') is True else t['no'])}</td></tr>")
    if not rows:
        return ""
    return (f"<h2 id=first-buyers class=s>{esc(t['w_fb'])}</h2><p class=hk-note>{esc(t['w_fb_note'])}</p>"
            + _tw([(t["c_wallet"], 0), (t["c_time"], 1), (t["c_prior"], 1), (t["c_x2"], 1), (t["c_dead"], 1),
                   (t["c_tracked"], 0)], rows))


def _tracked(lang, w):
    t = T[lang]
    rows = []
    for b in _l(w.get("tracked_wallets")):
        b = _d(b)
        link = wallet_link(b.get("wallet"))
        if not link:
            continue
        side = {"buy": t["buy"], "sell": t["sell"]}.get(_s(b.get("side")), "–")
        sol = _dec(b["sol"], 2, lang) if _isnum(b.get("sol")) else "–"
        rows.append(f"<tr><td>{link}</td><td class=n>{esc(_stamp(b.get('ts')))}</td><td>{esc(side)}</td>"
                    f"<td class=n>{sol}</td></tr>")
    if not rows:
        return ""
    return (f"<h2 id=tracked class=s>{esc(t['w_tw'])}</h2>"
            + _tw([(t["c_wallet"], 0), (t["c_time"], 1), (t["c_side"], 0), (t["c_sol"], 1)], rows))


def _calls(lang, w):
    t = T[lang]
    rows = []
    for c in _l(w.get("calls")):
        c = _d(c)
        h = _s(c.get("handle"), 40).lstrip("@")
        if not h:
            continue
        rows.append(f"<tr><td>@{esc(h)}</td><td class=n>{esc(_stamp(c.get('ts')))}</td>"
                    f"<td class=n>{esc(_usd(c.get('mcap'), lang))}</td></tr>")
    if not rows:
        return ""
    return (f"<h2 id=calls class=s>{esc(t['w_calls'])}</h2>"
            + _tw([(t["c_handle"], 0), (t["c_time"], 1), (t["c_mcap"], 1)], rows))


def _mentions(lang, w):
    t = T[lang]
    rows = [f"<tr><td class=n>{esc(_stamp(m.get('ts')))}</td><td class=n>{_num(m.get('n'), lang)}</td></tr>"
            for m in (_d(x) for x in _l(w.get("mentions"))) if _isnum(m.get("ts")) and _isnum(m.get("n"))]
    if not rows:
        return ""
    # 9.12. (judge audit): the table says its window (lane HK-ANALIZA: mentions_window, optional)
    win = _d(w.get("mentions_window"))
    note = ""
    if all(_isnum(win.get(k)) for k in ("from", "to", "entry_ts", "before_entry")):
        note = (f"<p class=hk-note>{esc(t['ment_win'].format(a=_stamp(win['from']), b=_stamp(win['to']), e=_stamp(win['entry_ts']), n=_num(win['before_entry'], lang)))}"
                "</p>")
    return (f"<h2 id=mentions class=s>{esc(t['w_ment'])}</h2>" + note
            + _tw([(t["c_time"], 1), (t["c_ment"], 1)], rows))


FB_GOOD_EN = "a first buyer whose earlier tokens went 2x at least half the time"
STILL_EN = "Still trading does not mean the price held"
WHOLE_EN = "Over the whole period: "


def _short_lines(src):
    """A box's lines in its short form (the overview): the first; the line saying that still trading is not the
    price holding (9.12., judge audit: a "still trading" box never reads as a price that held); and (9.12., verifier)
    after a lead saying the effect has weakened lately, the whole period and older months line it compares with."""
    weak = bool(src) and src[0].startswith(WEAK_EN)
    return src[:1] + [x for x in src[1:] if x.startswith(STILL_EN) or (weak and x.startswith(WHOLE_EN))]


def _wallets_word(lang, n):
    if lang == "hr":
        return "novčanik" if n % 10 == 1 and n % 100 != 11 else "novčanika"
    return "wallet" if n == 1 else "wallets"


def _spot(lang, w, items, d=None):
    """How to spot the next one; 9.12. (judge audit): when its lines name the first-buyer condition, how a reader can
    use it (10.12.: the token check, which lists a graduation's first 10 buyers with their record, and the Wallets
    page). 9.12. (verifier): with how many wallets the Wallets page lists (a short list: a first buyer missing from it
    can still have such a record)."""
    t = T[lang]
    block = _list_block("spot", t["w_spot"], items)
    if not block:
        return ""
    keys = w.get("spot_factors")
    fb = ("fb_good" in [_s(k) for k in keys] if isinstance(keys, list)
          else any(FB_GOOD_EN in _s(x) for x in _l(w.get("spot_next"))))
    if fb:
        ws = _d(d).get("wallets")
        more = ""
        if isinstance(ws, list):   # the rows the Wallets page shows (a valid address each)
            n = sum(1 for x in ws if isinstance(x, dict) and wallet_link(x.get("wallet")))
            more = " " + (t["spot_fb_n"].format(n=_num(n, lang), w=_wallets_word(lang, n)) if n else t["spot_fb_0"])
        chk = _check_path(lang)
        block += (f"<p class=hk-note>{esc(t['spot_fb'] + more)} "
                  + (f"<a href=\"{esc(chk)}\">{esc(t['spot_fb_check'])}</a> " if chk else "")
                  + f"<a href=\"{path_of('wallets', lang)}\">{esc(t['spot_fb_link'])}</a></p>")
    return block


def _dex(lang, w):
    t = T[lang]
    x = w.get("dex")
    if not isinstance(x, dict) or not x:
        return ""
    # 9.12. (review): "not seen" only when the orders were read (lane HK-ANALIZA: orders_read); every paid order of
    # its list (a boost, an ad) dated, not only the profile
    out = []
    if _isnum(x.get("paid_profile_ts")):
        out.append(f"<p>{esc(t['dex_paid'].format(d=_stamp(x['paid_profile_ts']) + ' UTC'))}</p>")
    elif x.get("orders_read") is not False:
        out.append(f"<p>{esc(t['dex_nopaid'])}</p>")
    paid = []
    for o in _l(x.get("paid"))[:10]:
        o = _d(o)
        kind = _s(o.get("kind"), 40)
        if not kind or not _isnum(o.get("ts")) or (kind == "tokenProfile" and _isnum(x.get("paid_profile_ts"))):
            continue
        when = t["dex_before"] if o.get("before_entry") is True else (t["dex_after"] if o.get("before_entry") is False
                                                                       else "")
        paid.append(f"<li>{esc(_stamp(o['ts']))} UTC: {esc(t['dex_kind'].get(kind, kind))}{esc(when)}</li>")
    if paid:
        out.append(f"<p>{esc(t['dex_orders'])}</p><ul>{''.join(paid)}</ul>")
    if _isnum(x.get("boosts")):
        out.append(f"<p>{esc(t['dex_boosts'].format(n=_num(x['boosts'], lang)))}</p>")
    # 9.12. (integration): no Telegram (out of every calculation and every figure the cluster shows, owner)
    socials = [(lab, _s(x.get(k), 200)) for k, lab in (("website", t["dex_site"]), ("x", "X"))]
    socials = [(lab, v) for lab, v in socials if v]
    if socials:   # plain text, not links: what the token's own profile says today
        asof = _date(x.get("as_of"), lang) if _isnum(x.get("as_of")) else "–"
        out.append(f"<p>{esc(t['dex_today'].format(d=asof))}</p><ul>"
                   + "".join(f"<li>{esc(lab)}: {esc(v)}</li>" for lab, v in socials) + "</ul>")
    return (f"<h2 id=dexscreener class=s>{esc(t['w_dex'])}</h2>" + "".join(out)) if out else ""


def _creator(lang, w):
    """The creator's record: facts with numbers and their period (owner, 8.12.), the address with its explorer link
    when lane HK-ANALIZA lists it. 9.12. (review): its period is {from, to, n} (all the creator's graduations in our
    data), its counts are the earlier ones known at the entry; a text period (older shape) still reads as before."""
    t = T[lang]
    c = _d(w.get("creator"))
    link = wallet_link(c.get("wallet"))
    per = c.get("period")
    lines = []
    if _isnum(c.get("launched")):
        if isinstance(per, dict):
            lines.append(t["cr_known"].format(l=_num(c.get("launched"), lang), d=_num(c.get("died"), lang),
                                              c=_num(c.get("crashed"), lang)))
            p = _d(per)
            if _isnum(p.get("from")) and _isnum(p.get("to")):
                lines.append(t["cr_period"].format(n=_num(p.get("n"), lang), a=_date(p["from"], lang),
                                                   b=_date(p["to"], lang)))
        else:
            per = _s(per, 80)
            lines.append(t["cr_line"].format(l=_num(c.get("launched"), lang), p=f" ({per})" if per else "",
                                             d=_num(c.get("died"), lang), c=_num(c.get("crashed"), lang)))
    if not link and not lines:
        return ""
    return (f"<h2 id=creator class=s>{esc(t['w_creator'])}</h2>" + (f"<p>{link}</p>" if link else "")
            + "".join(f"<p>{esc(x)}</p>" for x in lines))


HOLDER_KEYS = {   # the holder counts of lane HK-ANALIZA, named; any other key is shown as it is
    "en": {"at_grad": "Holders at graduation", "at_1h": "1 h after graduation", "at_24h": "24 h after graduation",
           "max_7d": "Most in the first 7 days", "n": "Holders"},
    "hr": {"at_grad": "Holderi pri bondanju", "at_1h": "1 h nakon bondanja", "at_24h": "24 h nakon bondanja",
           "max_7d": "Najviše u prvih 7 dana", "n": "Holderi"},
}


HOLDER_AGES = ("at_grad", "at_1h", "at_24h", "max_7d")


def _holders(lang, w):
    h = _d(w.get("holders"))
    # 14.12. (judge check): on every winner the four counts were one and the same number (one reading stored for all
    # four ages), which cannot be the count "at graduation": such a block is not shown
    ages = [h.get(k) for k in HOLDER_AGES if _isnum(h.get(k))]
    if len(ages) >= 2 and len(set(ages)) == 1:
        return ""
    rows = []
    for k, v in list(h.items())[:12]:
        key = HOLDER_KEYS[lang].get(_s(k, 60)) or _s(k, 60).replace("_", " ")
        if not key:
            continue
        if _isnum(v):
            val = _pct(v, lang) if ("share" in key or "pct" in key) and 0 <= v <= 1 else _dec(v, 0 if float(v).is_integer() else 2, lang)
        else:
            val = _s(v, 120)
        if val:
            rows.append(f"<dt>{esc(key)}</dt><dd>{esc(val)}</dd>")
    return (f"<h2 id=holders class=s>{esc(T[lang]['w_hold'])}</h2><dl class=hkp-dl>{''.join(rows)}</dl>"
            if rows else "")


def _lookalikes(lang, w):
    t = T[lang]
    rows = []
    for x in _l(w.get("lookalikes"))[:5]:
        x = _d(x)
        if not _s(x.get("symbol")):
            continue
        rows.append(f"<tr><td>{_token_link(lang, x.get('symbol'), x.get('pool'))}</td>"
                    f"<td>{esc(_tr(lang, _s(x.get('why_similar'), 300)) or '–')}</td>"
                    f"<td>{esc(_tr(lang, _s(x.get('outcome'), 300)) or '–')}"
                    f"</td></tr>")
    if not rows:
        return ""
    return (f"<h2 id=lookalikes class=s>{esc(t['w_look'])}</h2>"
            + _tw([(t["social_tok"], 0), (t["c_why_sim"], 0), (t["c_out"], 0)], rows))


def render_winner(lang, d, w):
    t = T[lang]
    name = _name(w)
    full = _s(w.get("name"), 60)
    h1 = f"{full} ({name})" if full and full != name else name
    out = [f"<section class=ph1><div class=crumb><a href=\"{path_of('winners', lang)}\">{esc(t['w_back'])}</a> / "
           f"{esc(name)}</div><h1>{esc(h1)}</h1>{_nfa(lang)}{_en_note(lang, d)}</section>"]
    texts = _rule_texts(d) if lang == "hr" else {}

    def tr_list(lg, xs):
        return [_tr(lg, _s(i), d, texts) for i in _l(xs)]
    for fn in (lambda lg, x: _facts(lg, x, d), lambda lg, x: _list_block("why", t["w_why"], tr_list(lg, x.get("why"))),
               lambda lg, x: _spot(lg, x, tr_list(lg, x.get("spot_next")), d),
               _timeline, _first_buyers, _tracked, _calls, _mentions, _dex, _creator, _holders, _lookalikes):
        part = _block(fn, lang, w)
        # 14.12. (judge check): the credit also under the blocks built on CoinGecko prices and holder counts further
        # down the page (how to spot the next one, timeline, first buyers' record, holders, similar tokens)
        if part and re.match(r"<h2 id=(spot|timeline|first-buyers|holders|lookalikes) ", part):
            part += _credit(lang)
        out.append(part)
    out.append(f"<p class=hk-more><a href=\"{path_of('winners', lang)}\">← {esc(t['w_back'])}</a></p>")
    out.append(_nfa(lang, short=True))
    return "".join(out)


def _wal_basis(lang, d):
    """10.12. (Helius plan): one line on what the list is built from (an older cache has none: "")."""
    b = _d(_d(d).get("wallets_basis"))
    n, w, k = b.get("n_graduations"), b.get("n_wallets"), b.get("first_n")
    if not (_isnum(n) and n > 0 and _isnum(w) and _isnum(k) and _gm(b.get("from_ts")) and _gm(b.get("to_ts"))):
        return ""
    t = T[lang]
    return ("<p class=hk-note>" + esc(t["wal_basis"].format(k=_num(k, lang), n=_num(n, lang), a=_date(b["from_ts"], lang),
                                                            b=_date(b["to_ts"], lang), w=_num(w, lang),
                                                            ww=_wallets_word(lang, w))) + "</p>")


def render_wallets(lang, d):
    t = T[lang]
    out = [f"<section class=ph1><h1>{esc(t['wal_h1'])}</h1><p class=hkp-lead>{esc(t['wal_lead'])}</p>"
           f"{_wal_basis(lang, d)}<p class=hk-note>{esc(t['wal_read'])}</p>{_nfa(lang)}{_en_note(lang, d)}</section>"]
    ws = [w for w in _l(_d(d).get("wallets")) if isinstance(w, dict)] if d else []
    rows = []
    for w in ws:
        link = wallet_link(w.get("wallet"))
        if not link:
            continue
        rec = []
        for r in _l(w.get("recent"))[:5]:
            r = _d(r)
            if _s(r.get("symbol")):
                # 9.12. (review): no bare multiple here (lane HK-ANALIZA's x is the token's peak): a multiple to the
                # top is shown only next to the price 24 h and 7 d after an entry (owner, 9.12.)
                rec.append(_token_link(lang, r.get("symbol"), r.get("pool"))
                           + (f" ({esc(_date(r.get('ts'), lang))})" if _isnum(r.get("ts")) else ""))
        text = _tr(lang, _s(w.get("text"), 300))
        rows.append(f"<tr><td>{link}" + (f"<br><small>{esc(text)}</small>" if text else "") + "</td>"
                    f"<td class=n>{_num(w.get('first_buyer_in'), lang)}</td><td class=n>{_num(w.get('x2'), lang)}</td>"
                    f"<td class=n>{_num(w.get('dead'), lang)}</td>"
                    f"<td>{esc(t['yes'] if w.get('tracked') is True else t['no'])}</td>"
                    f"<td>{', '.join(rec) or '–'}</td></tr>")
    if not rows:
        return "".join(out) + _measuring(lang)
    out.append(_tw([(t["c_wallet"], 0), (t["c_first"], 1), (t["c_x2"], 1), (t["c_dead"], 1), (t["c_tracked"], 0),
                    (t["c_recent"], 0)], rows))
    out.append(_credit(lang))   # 14.12. (HK-PRIJAVA): which tokens went 2x or died is read from CoinGecko's candles
    out.append(_nfa(lang, short=True))
    return "".join(out)


def render_coingecko(lang, d=None):
    t = T[lang]
    out = [f"<section class=ph1><h1>{esc(t['cg_h1'])}</h1><p class=hkp-lead>{esc(t['cg_lead'])}</p></section>"]
    try:
        from ui import hackathon
        out.append(hackathon._coingecko(lang))   # the same table as on /hackathon (the tracker's own call counts)
    except Exception as e:  # noqa: BLE001 - the cards below stand without the table
        print(f"hkpages: coingecko: {type(e).__name__}: {e}"[:200], flush=True)
        out.append(_measuring(lang))
    cards = "".join(f"<div class=hkp-card><h3>{esc(title)}</h3><p>{esc(what)}</p><p class=hkp-m>{esc(data)}</p>"
                    f"<p><a class=hkp-o href=\"{esc(href)}\">{esc(t['cg_link'])} →</a></p></div>"
                    for href, title, what, data in CG_PAGES[lang])
    out.append(f"<h2 id=cg-pages class=s>{esc(t['cg_pages_h'])}</h2><div class=hkp-cards>{cards}</div>")
    out.append(_nfa(lang, short=True))
    return "".join(out)


# ---------- frame and routing -----------------------------------------------------------------------------------------

def _block(fn, *a):
    """One block never costs a page: "" and a one-line error."""
    try:
        return fn(*a) or ""
    except Exception as e:  # noqa: BLE001
        print(f"hkpages: {getattr(fn, '__name__', 'blok')}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


NOINDEX_META = ('<meta name=robots content="noindex,follow">', '<meta name=robots content="noindex,nofollow">')


def nofollow(html):
    """The shell's noindex meta says "noindex,follow"; every hackathon page follows nothing."""
    return html.replace(NOINDEX_META[0], NOINDEX_META[1], 1)


def shell(lang, key, title, desc, path_en, path_hr, body, not_found=False):
    from ui import hackathon
    from ui import hkbar
    from ui import public as P
    html = P._shell(lang, title, desc, path_en, path_hr,
                    hackathon.CSS + CSS + hkbar.bar(lang, key) + body, noindex=True, not_found=not_found)
    return nofollow(html)


def not_found_page(lang):
    t = T[lang]
    body = f"<section class=ph1><h1>{esc(t['nf_title'])}</h1><p>{esc(t['nf_p'])}</p></section>"
    return shell(lang, None, t["nf_title"], t["nf_p"], OVERVIEW[0], OVERVIEW[1], body, not_found=True)


def page(lang, key, d, slug=None):
    """(code, html) of one subpage from the dict d (None: "being measured")."""
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    if key == "winner":
        if not d and slug:
            # 9.12. (integration): before the first analysis (or with an unreadable cache) a winner's address cannot
            # be told from an unknown one: "being measured" (200, noindex, nofollow); with the cache an unknown is 404
            return 200, shell(lang, "winners", t["win_title"], t["win_desc"], winner_path(slug, "en"),
                              winner_path(slug, "hr"), _measuring(lang))
        w = find_winner(d, slug) if d and slug else None
        if w is None:
            return 404, not_found_page(lang)
        name = _name(w)
        body = _block(render_winner, lang, d, w) or _measuring(lang)
        return 200, shell(lang, "winners", t["w_title"].format(s=name), t["w_desc"].format(s=name),
                          winner_path(slug, "en"), winner_path(slug, "hr"), body)
    fn, tk, dk = {"what": (render_what, "what_title", "what_desc"),
                  "winners": (render_winners, "win_title", "win_desc"),
                  "wallets": (render_wallets, "wal_title", "wal_desc"),
                  "coingecko": (render_coingecko, "cg_title", "cg_desc")}[key]
    body = _block(fn, lang, d) or _measuring(lang)
    return 200, shell(lang, key, t[tk], t[dk], SUB[key][0], SUB[key][1], body)


def is_path(path):
    """True for /hackathon, /hr/hackathon and every path under them (an unknown one answers 404)."""
    return path in OVERVIEW or path.startswith(("/hackathon/", "/hr/hackathon/"))


def route(path):
    """(code, body bytes, content type) for a subpage or analysis.json, or None for the overview pages (ui/hackathon
    renders those) and paths outside the cluster. Never raises."""
    if path in OVERVIEW or not is_path(path):
        return None
    lang = "hr" if path.startswith("/hr/") else "en"
    try:
        if path == JSON_PATH:
            code, body = analysis_json()
            return code, body, "application/json"
        for key, (en, hr) in SUB.items():
            if path in (en, hr):
                code, html = page("en" if path == en else "hr", key, load() if key != "coingecko" else None)
                return code, html.encode("utf-8"), "text/html"
        pre = WIN_PREFIX[lang]
        if path.startswith(pre):
            slug = path[len(pre):]
            if SLUG.fullmatch(slug):
                code, html = page(lang, "winner", load(), slug)
                return code, html.encode("utf-8"), "text/html"
        return 404, not_found_page(lang).encode("utf-8"), "text/html"
    except Exception as e:  # noqa: BLE001 - one calm page, never a traceback
        print(f"hkpages: {path[:80]}: {type(e).__name__}: {e}"[:200], flush=True)
        if path == JSON_PATH:
            return 404, json.dumps({"error": T["en"]["json_none"]}).encode("utf-8"), "application/json"
        body = (f"<!doctype html><meta charset=utf-8><meta name=robots content=\"noindex,nofollow\">"
                f"<p>{esc(T[lang]['measuring'])}</p>")
        return 200, body.encode("utf-8"), "text/html"
